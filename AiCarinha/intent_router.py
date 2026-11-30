import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Optional


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Action:
    kind: str       # claude_send | claude_new | claude_open | gemini | search | open_app | enter | pause | unknown
    text: str = ""


class WakeWordGate:
    """Filtra falas: só passa o que vier depois de 'Ai Carinha'.
    'Ai Carinha' sozinho arma a escuta por alguns segundos."""

    def __init__(self, pattern: str, armed_timeout_s: float = 8) -> None:
        self.re = re.compile(pattern, re.IGNORECASE)
        self.timeout = armed_timeout_s
        self.armed_until = 0.0

    def feed(self, text: str, now: float) -> Optional[str]:
        """None = ignorar | "" = armado (só palavra de ativação) | texto = comando."""
        m = self.re.match(text)
        if m:
            rest = text[m.end():].strip()
            if rest:
                self.armed_until = 0.0
                return rest
            self.armed_until = now + self.timeout
            return ""
        if now < self.armed_until:
            self.armed_until = 0.0
            return text.strip()
        return None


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
SEARCH = ("pesquisar", "pesquisa", "procurar", "procura", "buscar", "busca")
GEMINI = ("abrir o gemini", "abrir gemini", "abre o gemini", "abre gemini", "gemini")
CLAUDE_NEW = ("claude novo projeto", "claude nova conversa", "claude iniciar projeto",
              "novo projeto", "nova conversa", "iniciar projeto")
CLAUDE_OPEN = ("abrir o claude", "abrir claude", "abre o claude", "abre claude")
CLAUDE = ("claude",)
OPEN = ("abrir o", "abrir a", "abrir meu", "abrir minha", "abrir", "abre o", "abre a", "abre meu", "abre minha", "abre")


def route(command: str, apps: Dict[str, str]) -> Action:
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
        for key, path in apps.items():
            if normalize(key) == name:
                return Action("open_app", path)
        return Action("unknown", name)

    # Padrão: tudo que não é comando vai como mensagem para o Claude
    return Action("claude_send", command.strip())
