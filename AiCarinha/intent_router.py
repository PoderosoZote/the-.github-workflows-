import difflib
import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from speech_filter import normalize  # noqa: F401  (reexportado)


@dataclass
class Action:
    kind: str  # claude_send | claude_new | claude_open | gemini | search | open_app | enter | pause | unknown
    text: str = ""
    label: str = ""


# ---------- palavra de ativação ----------
# Como o Whisper costuma escrever "Ai Carinha": "Aí, carinha", "Ai Karinha",
# "A carinha", "Hey Carinha", "Ah carinha", "Aicarinha", às vezes só "Carinha".
INTERJECTIONS = {"ai", "ei", "hei", "hey", "rei", "oi", "ah", "a", "e", "hai", "hi", "ay", "aii",
                 "aie", "olha", "o", "ow", "ou"}


def _tokens(text: str) -> List[Tuple[str, int]]:
    """(palavra normalizada, índice da palavra original)."""
    out = []
    for i, word in enumerate(text.split()):
        for tok in normalize(word).split():
            out.append((tok, i))
    return out


def _sim(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def _wphon(s: str) -> str:
    """Grafias que soam igual: "Karinha"/"Carina"/"Carinha" -> "carina"."""
    return s.replace("k", "c").replace("y", "i").replace("h", "")


def _core_sim(tok: str, core: str) -> float:
    """Similaridade com o núcleo ("carinha"). Exige a mesma letra inicial:
    "farinha", "marinha", "sardinha" não acordam o assistente."""
    a, b = _wphon(tok), _wphon(core)
    if not a or not b or a[0] != b[0]:
        return 0.0
    return _sim(a, b)


class WakeWordGate:
    """Só passa o que vier depois da palavra de ativação.
    A palavra sozinha arma a escuta por alguns segundos."""

    def __init__(self, wake_words: Sequence[str] = ("ai carinha",), armed_timeout_s: float = 8,
                 fuzzy: float = 0.78, search_words: int = 4) -> None:
        self.phrases = [normalize(w).split() for w in wake_words if normalize(w)]
        self.timeout = armed_timeout_s
        self.fuzzy = fuzzy
        self.search_words = max(1, search_words)
        self.armed_until = 0.0

    def _match_at(self, toks: List[Tuple[str, int]], i: int,
                  allow_core_only: bool = False) -> Optional[int]:
        """Posição do token logo após a palavra de ativação, se ela começar em i."""
        for phrase in self.phrases:
            core = phrase[-1]
            lead = phrase[:-1]
            n = len(toks)
            # "aicarinha" colado
            if _sim(_wphon(toks[i][0]), _wphon("".join(phrase))) >= max(self.fuzzy, 0.9):
                return i + 1
            # interjeição/1ª palavra + núcleo ("ai carinha", "ei karinha", "aí, carina")
            if lead and i + len(lead) < n:
                head = toks[i:i + len(lead)]
                head_ok = all(t in INTERJECTIONS or _sim(t, w) >= self.fuzzy
                              for (t, _), w in zip(head, lead))
                if head_ok and _core_sim(toks[i + len(lead)][0], core) >= self.fuzzy:
                    return i + len(lead) + 1
            # só o núcleo ("Carinha, abrir...") — só no começo da frase e quase igual,
            # senão "que carinha fofa" ou "ela caminha" acordariam o assistente
            if (i == 0 or allow_core_only) and _core_sim(toks[i][0], core) >= 0.9:
                return i + 1
        return None

    def find(self, text: str) -> Optional[str]:
        """Comando depois da palavra de ativação ("" se só ela), ou None."""
        toks = _tokens(text)
        if not toks:
            return None
        for i in range(min(self.search_words, len(toks))):
            end = self._match_at(toks, i)
            if end is None:
                continue
            # "Ai Carinha, Ai Carinha, abrir..." -> pula repetições
            while end < len(toks):
                nxt = self._match_at(toks, end, allow_core_only=True)
                if nxt is None:
                    break
                end = nxt
            if end >= len(toks):
                return ""
            words = text.split()
            return " ".join(words[toks[end][1]:]).strip(" ,.;:!?-")
        return None

    def feed(self, text: str, now: float) -> Optional[str]:
        """None = ignorar | "" = armado (só palavra de ativação) | texto = comando."""
        rest = self.find(text)
        if rest is not None:
            if rest:
                self.armed_until = 0.0
                return rest
            self.armed_until = now + self.timeout
            return ""
        if now < self.armed_until:
            self.armed_until = 0.0
            return text.strip()
        return None


# ---------- comandos ----------
def _drop_words(original: str, n: int) -> str:
    words = original.split()
    return " ".join(words[n:]).strip(" ,.;:!?-")


def _match_prefix(norm: str, prefixes) -> Optional[int]:
    """Número de palavras do prefixo encontrado (mais longo primeiro)."""
    for p in sorted(prefixes, key=len, reverse=True):
        if norm == p or norm.startswith(p + " "):
            return len(p.split())
    return None


PAUSE = ("pausar escuta", "parar escuta", "pausar", "dormir")
ENTER = ("enviar", "mandar", "confirmar", "pode enviar", "pode mandar", "pode comecar")
SEARCH = ("pesquisar", "pesquisa", "pesquise", "procurar", "procura", "procure", "buscar", "busca", "busque")
GEMINI = ("abrir o gemini", "abrir gemini", "abre o gemini", "abre gemini", "abra o gemini", "abra gemini", "gemini")
CLAUDE_NEW = ("claude novo projeto", "claude nova conversa", "claude iniciar projeto",
              "novo projeto", "nova conversa", "iniciar projeto")
CLAUDE_OPEN = ("abrir o claude", "abrir claude", "abre o claude", "abre claude", "abra o claude", "abra claude")
CLAUDE = ("claude",)
_VERBS = ("abrir", "abre", "abra", "iniciar", "inicia", "inicie", "executar", "executa", "execute",
          "rodar", "roda", "rode", "ligar", "liga", "ligue")
_ARTS = ("o", "a", "os", "as", "meu", "minha", "o app", "o aplicativo", "o programa")
OPEN = tuple(f"{v} {a}" for v in _VERBS for a in _ARTS) + _VERBS


def route(command: str, catalog) -> Action:
    """catalog: AppCatalog (ou dict nome->alvo, por compatibilidade)."""
    if isinstance(catalog, dict):
        from apps import AppCatalog
        catalog = AppCatalog(catalog, auto_discover=False)

    norm = normalize(command)
    if not norm:
        return Action("unknown")
    if norm in PAUSE:
        return Action("pause")
    if norm in ENTER:
        return Action("enter")

    n = _match_prefix(norm, SEARCH)
    if n is not None:
        q = _drop_words(command, n)
        return Action("search", q) if q else Action("unknown")

    n = _match_prefix(norm, GEMINI)
    if n is not None:
        rest = _drop_words(command, n)
        rest = re.sub(r"^(e\s+)?(perguntar|pergunta|pergunte)\s+", "", rest, flags=re.IGNORECASE)
        return Action("gemini", rest)

    n = _match_prefix(norm, CLAUDE_NEW)
    if n is not None:
        return Action("claude_new", _drop_words(command, n))

    n = _match_prefix(norm, CLAUDE_OPEN)
    if n is not None:
        rest = _drop_words(command, n)
        return Action("claude_send", rest) if rest else Action("claude_open")

    n = _match_prefix(norm, CLAUDE)
    if n is not None:
        rest = _drop_words(command, n)
        return Action("claude_send", rest) if rest else Action("claude_open")

    n = _match_prefix(norm, OPEN)
    if n is not None:
        name = " ".join(norm.split()[n:])
        hit = catalog.find(name) if name else None
        if hit:
            return Action("open_app", hit[1], hit[0])
        return Action("unknown", name)

    # Só o nome de um app ("Ai Carinha, Spotify") -> abre, se bater quase certinho
    if len(norm.split()) <= 3:
        hit = catalog.find(norm, min_score=0.9)
        if hit:
            return Action("open_app", hit[1], hit[0])

    # Padrão: tudo que não é comando vai como mensagem para o Claude
    return Action("claude_send", command.strip())
