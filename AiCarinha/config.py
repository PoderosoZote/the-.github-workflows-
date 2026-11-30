import json
import os

APP_NAME = "AiCarinha"
APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_NAME)
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
LOG_PATH = os.path.join(APP_DIR, "log.txt")
APPS_LIST_PATH = os.path.join(APP_DIR, "apps_encontrados.txt")

DEFAULTS = {
    "config_version": 4,

    # Ativação: frases aceitas (tolera "Aí carinha", "Ei Karinha", "Aicarinha"...)
    "wake_words": ["ai carinha"],
    "wake_fuzzy": 0.78,            # 0-1: menor = aceita mais variações
    "wake_search_words": 4,        # a palavra de ativação pode vir até a 4ª palavra
    "armed_timeout_s": 8,

    # Microfone
    "input_device": None,          # null = padrão do Windows | número | parte do nome ("Headset")
    "vad_aggressiveness": 3,       # 0-3: 3 = ignora mais ruído
    "silence_ms": 600,
    "max_utterance_s": 15,
    "min_rms": 0.012,              # volume mínimo para considerar fala (ruído fica abaixo)
    "max_audio_age_s": 6,          # fala que esperou mais que isso na fila é descartada

    # Reconhecimento de voz (offline)
    "model_size": "small",         # tiny | base | small | medium
    "device": "cpu",               # cpu | cuda
    "compute_type": "int8",        # int8 (cpu) | float16 (cuda)
    "language": "pt",
    "stt_prompt": "Ai Carinha.",
    "no_speech_threshold": 0.6,
    "logprob_threshold": -1.0,

    # Alvos
    "claude_path": r"%LOCALAPPDATA%\AnthropicClaude\claude.exe",
    "chrome_path": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "gemini_url": "https://gemini.google.com/app",
    "search_url": "https://www.google.com/search?q={q}",
    "claude_new_chat_hotkey": "ctrl+n",
    "auto_send": True,
    "gemini_load_wait_s": 10,

    # Segurança
    "kill_switch": "ctrl+alt+p",
    "allowed_processes": ["claude.exe", "chrome.exe"],

    # Apps: além destes, tudo do Menu Iniciar é encontrado sozinho
    # (bandeja > "Ver apps reconhecidos"). Use para apelidos: "nome falado": "alvo"
    "auto_discover_apps": True,
    "app_match_cutoff": 0.72,
    "apps": {
        "bloco de notas": "notepad.exe",
        "calculadora": "calc.exe",
        "explorador": "explorer.exe",
        "explorador de arquivos": "explorer.exe",
        "meus arquivos": "explorer.exe",
        "paint": "mspaint.exe",
        "prompt de comando": "cmd.exe",
        "terminal": "wt.exe",
        "powershell": "powershell.exe",
        "gerenciador de tarefas": "taskmgr.exe",
        "configuracoes": "ms-settings:",
        "configurações": "ms-settings:",
        "spotify": "spotify:",
        "whatsapp": "whatsapp:",
        "chrome": "chrome.exe",
        "navegador": "chrome.exe",
        "pseudosleep": r"%USERPROFILE%\Documents\Apps\PseudoSleep\PseudoSleep.exe",
        "pseudo sleep": r"%USERPROFILE%\Documents\Apps\PseudoSleep\PseudoSleep.exe",
    },
}

# Na atualização de versão estes valores voltam ao padrão novo
RESET_ON_UPGRADE = ("wake_word_regex", "config_version", "silence_ms", "gemini_load_wait_s",
                    "vad_aggressiveness", "max_utterance_s")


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
        for key in RESET_ON_UPGRADE:
            user.pop(key, None)
    cfg = dict(DEFAULTS)
    cfg.update(user)
    cfg["apps"] = {**DEFAULTS["apps"], **user.get("apps", {})}
    if isinstance(cfg.get("wake_words"), str):
        cfg["wake_words"] = [cfg["wake_words"]]
    if outdated or not user:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg
