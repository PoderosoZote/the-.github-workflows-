"""Catálogo de aplicativos: o que dá para abrir com "Ai Carinha, abrir <nome>".

Fontes, em ordem de prioridade:
  1. "apps" do config.json (o que você cadastrou à mão, sempre vence)
  2. Atalhos do Menu Iniciar (.lnk do usuário e de todos os usuários)
  3. Apps da Microsoft Store (Get-StartApps: WhatsApp, Spotify da Store, etc.)

A busca tolera erro de transcrição: "abrir o uórd" acha "Word",
"abrir chrome" acha "Google Chrome", "abrir whats" acha "WhatsApp".
"""
import difflib
import logging
import os
import subprocess
import sys
import threading
from typing import Dict, List, Optional, Tuple

from speech_filter import normalize

log = logging.getLogger(__name__)

# Palavras que não ajudam a identificar o app
NOISE_WORDS = {"microsoft", "google", "adobe", "the", "app", "aplicativo", "programa",
               "o", "a", "os", "as", "meu", "minha", "do", "da", "de", "x64", "x86", "64", "bit"}
# Atalhos do Menu Iniciar que não são apps
SKIP_WORDS = ("uninstall", "desinstalar", "remover", "readme", "leia me", "help", "ajuda",
              "manual", "documentation", "documentacao", "website", "site", "license",
              "licenca", "release notes", "changelog", "support", "suporte")


def _phon(s: str) -> str:
    """Aproxima como nomes em inglês saem na transcrição em português
    ("spotfai" ~ "spotify", "uórd" ~ "word", "discórdi" ~ "discord")."""
    for a, b in (("ph", "f"), ("y", "i"), ("w", "u"), ("k", "c"), ("q", "c"), ("ai", "i"),
                 ("ei", "i"), ("ou", "o"), ("uo", "o"), ("h", ""), ("ee", "i"), ("oo", "u")):
        s = s.replace(a, b)
    s = s.rstrip("ie") if len(s) > 4 else s
    return s


def _ratio(a: str, b: str) -> float:
    return max(difflib.SequenceMatcher(None, a, b).ratio(),
               difflib.SequenceMatcher(None, _phon(a), _phon(b)).ratio())


def _key(name: str) -> str:
    words = [w for w in normalize(name).split() if w not in NOISE_WORDS]
    return " ".join(words) or normalize(name)


class AppCatalog:
    def __init__(self, manual: Dict[str, str], auto_discover: bool = True,
                 fuzzy_cutoff: float = 0.72) -> None:
        self.manual = dict(manual)
        self.auto_discover = auto_discover
        self.cutoff = fuzzy_cutoff
        self.discovered: Dict[str, Tuple[str, str]] = {}  # chave -> (nome exibido, alvo)
        self._lock = threading.Lock()
        self.ready = threading.Event()

    # ---------- descoberta ----------
    def refresh_async(self) -> None:
        threading.Thread(target=self.refresh, daemon=True).start()

    def refresh(self) -> None:
        found: Dict[str, Tuple[str, str]] = {}
        if self.auto_discover and sys.platform == "win32":
            for name, target in self._store_apps() + self._start_menu():
                key = _key(name)
                if key and key not in found:
                    found[key] = (name, target)
        with self._lock:
            self.discovered = found
        self.ready.set()
        log.info("Apps encontrados automaticamente: %d (+ %d do config)", len(found), len(self.manual))

    @staticmethod
    def _start_menu() -> List[Tuple[str, str]]:
        roots = [
            os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
            os.path.expandvars(r"%PROGRAMDATA%\Microsoft\Windows\Start Menu\Programs"),
        ]
        out = []
        for root in roots:
            for dirpath, _, files in os.walk(root):
                for f in files:
                    if not f.lower().endswith((".lnk", ".url", ".appref-ms")):
                        continue
                    name = os.path.splitext(f)[0]
                    if any(w in normalize(name) for w in SKIP_WORDS):
                        continue
                    out.append((name, os.path.join(dirpath, f)))
        return out

    @staticmethod
    def _store_apps() -> List[Tuple[str, str]]:
        """Get-StartApps lista tudo do Menu Iniciar, inclusive apps da Store."""
        try:
            flags = 0x08000000  # CREATE_NO_WINDOW
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                 "Get-StartApps | ForEach-Object { $_.Name + \"`t\" + $_.AppID }"],
                capture_output=True, timeout=20, creationflags=flags)
            text = res.stdout.decode("utf-8", errors="replace")
        except Exception:
            log.exception("Get-StartApps falhou; usando só os atalhos do Menu Iniciar")
            return []
        out = []
        for line in text.splitlines():
            if "\t" not in line:
                continue
            name, app_id = line.split("\t", 1)
            name, app_id = name.strip(), app_id.strip()
            if not name or not app_id or any(w in normalize(name) for w in SKIP_WORDS):
                continue
            out.append((name, "shell:AppsFolder\\" + app_id))
        return out

    # ---------- busca ----------
    def entries(self) -> Dict[str, Tuple[str, str]]:
        """chave normalizada -> (nome exibido, alvo). Manual sobrescreve automático."""
        with self._lock:
            merged = dict(self.discovered)
        for name, target in self.manual.items():
            merged[_key(name)] = (name, target)
            merged.setdefault(normalize(name), (name, target))
        return merged

    def find(self, spoken: str, min_score: Optional[float] = None) -> Optional[Tuple[str, str]]:
        """(nome exibido, alvo) ou None."""
        cutoff = self.cutoff if min_score is None else min_score
        name = normalize(spoken)
        key = _key(spoken)
        if not name:
            return None
        entries = self.entries()
        # 1) igual
        for k in (normalize(spoken), key):
            if k in entries:
                return entries[k]
        best, best_score = None, 0.0
        spoken_words = key.split()
        for k, val in entries.items():
            kw = k.split()
            # 2) todas as palavras faladas estão no nome ("chrome" -> "google chrome")
            if spoken_words and all(w in kw for w in spoken_words):
                score = 0.92 + 0.05 * (len(spoken_words) / max(1, len(kw)))
            # 3) prefixo: "whats" -> "whatsapp"
            elif len(key) >= 4 and k.startswith(key):
                score = 0.85
            else:
                score = _ratio(key, k)
                # compara também só com a 1ª palavra do nome ("spotfai" ~ "spotify")
                if kw:
                    score = max(score, _ratio(key, kw[0]) - 0.04)
            if score > best_score:
                best, best_score = val, score
        if best and best_score >= cutoff:
            return best
        return None

    def dump(self, path: str) -> None:
        entries = self.entries()
        with open(path, "w", encoding="utf-8") as f:
            f.write("Apps que o Ai Carinha consegue abrir (diga: Ai Carinha, abrir <nome>)\n")
            f.write("Para dar um apelido, cadastre em \"apps\" no config.json: "
                    "\"nome falado\": \"alvo\"\n\n")
            for k in sorted(entries):
                name, target = entries[k]
                f.write(f"{name}\t->\t{target}\n")
