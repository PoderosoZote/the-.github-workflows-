import json
import os

APP_NAME = "AiCarinha"
APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_NAME)
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
LOG_PATH = os.path.join(APP_DIR, "log.txt")

DEFAULTS = {
    # Ativação
    "config_version": 3,
    "wake_word_regex": r"^(?:\W*(?:a[ií]|ei|hei|rei|hey|oi)\W*carinha\b)+\W*",
    "armed_timeout_s": 8,

    # Reconhecimento de voz (offline)
    "model_size": "small",          # tiny | base | small | medium
    "device": "cpu",                # cpu | cuda
    "compute_type": "int8",         # int8 (cpu) | float16 (cuda)
    "language": "pt",
    "vad_aggressiveness": 2,        # 0-3
    "silence_ms": 500,
    "max_utterance_s": 20,

    # Alvos
    "claude_path": r"%LOCALAPPDATA%\AnthropicClaude\claude.exe",
    "chrome_path": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "gemini_url": "https://gemini.google.com/app",
    "search_url": "https://www.google.com/search?q={q}",
    "claude_new_chat_hotkey": "ctrl+n",
    "auto_send": True,
    "gemini_load_wait_s": 10,      # tempo máximo; segue assim que a página abre

    # Segurança
    "kill_switch": "ctrl+alt+p",
    "allowed_processes": ["claude.exe", "chrome.exe"],

    # Apps locais: "nome falado": "caminho"
    "apps": {
        "bloco de notas": "notepad.exe",
        "calculadora": "calc.exe",
        "explorador": "explorer.exe",
        "spotify": "spotify:",
    },
}


def load_config() -> dict:
    os.makedirs(APP_DIR, exist_ok=True)
    user = {}
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                user = json.load(f)
        except Exception:
            user = {}
    outdated = user.get("config_version", 0) < DEFAULTS["config_version"]
    if outdated:
        # Versão nova: palavra de ativação e versão vêm do padrão
        for key in ("wake_word_regex", "config_version", "silence_ms", "gemini_load_wait_s"):
            user.pop(key, None)
    cfg = dict(DEFAULTS)
    cfg.update(user)
    cfg["apps"] = {**DEFAULTS["apps"], **user.get("apps", {})}
    if outdated or not user:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg
