import logging
import os
import queue
import threading
import time
import tkinter as tk

from PIL import Image, ImageDraw

from config import APP_NAME, CONFIG_PATH, LOG_PATH, load_config
from intent_router import Action, WakeWordGate, route
from overlay import Overlay, resource

log = logging.getLogger(APP_NAME)

TRAY_COLORS = {"loading": (240, 180, 0), "idle": (30, 180, 90), "listening": (30, 180, 90),
               "armed": (40, 120, 240), "thinking": (240, 180, 0), "working": (40, 120, 240),
               "done": (30, 180, 90), "paused": (120, 120, 120), "error": (220, 50, 50)}

DESCRIBE = {
    "claude_send": "Enviando ao Claude",
    "claude_new": "Novo projeto no Claude",
    "claude_open": "Abrindo o Claude",
    "enter": "Enviando no Claude",
    "gemini": "Abrindo o Gemini",
    "search": "Pesquisando",
    "open_app": "Abrindo",
}


def tray_image(color) -> Image.Image:
    path = resource("logo.png")
    base = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    d.ellipse((2, 2, 62, 62), fill=color)
    if path:
        try:
            logo = Image.open(path).convert("RGBA")
            bbox = logo.getbbox()
            if bbox:
                logo = logo.crop(bbox)
            logo.thumbnail((40, 40), Image.LANCZOS)
            base.alpha_composite(logo, ((64 - logo.width) // 2, (64 - logo.height) // 2))
            return base
        except Exception:
            pass
    d.ellipse((22, 16, 42, 40), fill=(255, 255, 255))
    d.rectangle((29, 40, 35, 50), fill=(255, 255, 255))
    return base


def beep(freq: int, ms: int = 90) -> None:
    def _b():
        try:
            import winsound
            winsound.Beep(freq, ms)
        except Exception:
            pass
    threading.Thread(target=_b, daemon=True).start()


class Assistant:
    def __init__(self) -> None:
        self.cfg = load_config()
        self.audio_q: "queue.Queue" = queue.Queue()
        self.ui_q: "queue.Queue" = queue.Queue()
        self.capture = None
        self.icon = None
        self.state = "loading"
        self.gate = WakeWordGate(self.cfg["wake_word_regex"], self.cfg["armed_timeout_s"])

    # ---------- estado / interface ----------
    def set_state(self, state: str, text: str = "") -> None:
        self.state = state
        self.ui_q.put(("state", (state, text)))
        if self.icon:
            try:
                self.icon.icon = tray_image(TRAY_COLORS.get(state, (30, 180, 90)))
                self.icon.title = f"Ai Carinha — {state}"
            except Exception:
                pass

    def resting_state(self) -> str:
        if self.capture and self.capture.paused.is_set():
            return "paused"
        return "armed" if time.monotonic() < self.gate.armed_until else "idle"

    def on_audio_event(self, kind: str, value=None) -> None:
        if self.state == "paused":
            return
        if kind == "speech_start" and self.state in ("idle", "armed"):
            self.ui_q.put(("state", ("listening", "")))
            self.state = "listening"
        elif kind == "level":
            self.ui_q.put(("level", value))
        elif kind == "speech_end":
            self.ui_q.put(("state", ("thinking", "")))
            self.state = "thinking"
        elif kind == "speech_discard" and self.state == "listening":
            self.set_state(self.resting_state())

    def toggle_pause(self, *_):
        if not self.capture:
            return
        if self.capture.paused.is_set():
            self.capture.paused.clear()
            self.set_state("idle")
            beep(660)
        else:
            self.capture.paused.set()
            self.set_state("paused", "Ctrl+Alt+P para voltar")
            beep(330)

    def build_icon(self):
        import pystray
        menu = pystray.Menu(
            pystray.MenuItem("Pausar / Retomar", self.toggle_pause, default=True),
            pystray.MenuItem("Abrir configuração", lambda *_: os.startfile(CONFIG_PATH)),
            pystray.MenuItem("Abrir log", lambda *_: os.startfile(LOG_PATH)),
            pystray.MenuItem("Sair", self.quit),
        )
        self.icon = pystray.Icon(APP_NAME, tray_image(TRAY_COLORS["loading"]), "Ai Carinha", menu)
        return self.icon

    def quit(self, *_):
        if self.capture:
            self.capture.stopped.set()
        if self.icon:
            self.icon.stop()
        self.ui_q.put(("quit", None))

    # ---------- núcleo ----------
    def worker(self) -> None:
        from stt_engine import SpeechCapture, Transcriber
        from ui_automation import Automator
        try:
            self.set_state("loading", "Preparando a voz (1ª vez demora)")
            stt = Transcriber(self.cfg["model_size"], self.cfg["device"],
                              self.cfg["compute_type"], self.cfg["language"])
            # aquece o modelo: o 1º comando não fica lento
            import numpy as np
            stt.transcribe(np.zeros(16000, dtype=np.float32))
            self.automator = Automator(self.cfg)
            self.capture = SpeechCapture(self.audio_q, self.cfg["vad_aggressiveness"],
                                         self.cfg["silence_ms"], self.cfg["max_utterance_s"],
                                         on_event=self.on_audio_event)
            self.capture.start()
        except Exception:
            log.exception("Falha ao iniciar")
            self.set_state("error", "Ver log")
            return

        try:
            import keyboard
            keyboard.add_hotkey(self.cfg["kill_switch"], self.toggle_pause)
        except Exception:
            log.exception("Atalho de emergência não registrado")

        self.set_state("done", 'Diga "Ai Carinha"')
        log.info("Pronto")

        while not self.capture.stopped.is_set():
            try:
                audio = self.audio_q.get(timeout=0.5)
            except queue.Empty:
                if self.state == "armed" and time.monotonic() >= self.gate.armed_until:
                    self.set_state("idle")
                continue
            if self.capture.paused.is_set():
                continue
            t0 = time.monotonic()
            try:
                text = stt.transcribe(audio)
            except Exception:
                log.exception("Erro na transcrição")
                self.set_state(self.resting_state())
                continue
            log.info("Ouvido (%.1fs áudio, %.2fs): %s", len(audio) / 16000, time.monotonic() - t0, text)
            cmd = self.gate.feed(text, time.monotonic()) if text else None
            if cmd is None:
                self.set_state(self.resting_state())
                continue
            if cmd == "":
                beep(880)
                self.set_state("armed", "Diga o comando")
                continue
            beep(660)
            self.execute(route(cmd, self.cfg["apps"]), cmd)

    def execute(self, a: Action, spoken: str) -> None:
        log.info("Ação: %s | %s", a.kind, a.text)
        if a.kind == "pause":
            self.toggle_pause()
            return
        if a.kind == "unknown":
            self.set_state("error", f"Não conheço: {a.text}" if a.text else spoken)
            beep(300, 160)
            return
        detail = a.text if a.kind in ("search", "gemini", "claude_send", "claude_new") else ""
        if a.kind == "open_app":
            detail = next((k for k, v in self.cfg["apps"].items() if v == a.text), a.text)
        self.set_state("working", f"{DESCRIBE.get(a.kind, a.kind)} {detail}".strip())
        au = self.automator
        try:
            if a.kind == "enter":
                ok = au.press_enter_claude()
            elif a.kind == "claude_open":
                ok = au.open_claude() is not None
            elif a.kind == "claude_send":
                ok = au.send_to_claude(a.text)
            elif a.kind == "claude_new":
                ok = au.send_to_claude(a.text, new_chat=True)
            elif a.kind == "gemini":
                ok = au.gemini(a.text)
            elif a.kind == "search":
                ok = au.search(a.text)
            elif a.kind == "open_app":
                ok = au.open_app(a.text)
            else:
                ok = False
        except Exception:
            log.exception("Erro executando %s", a.kind)
            ok = False
        if ok:
            self.set_state("done", spoken)
        else:
            self.set_state("error", "Ver log (bandeja > Abrir log)")
            beep(300, 160)

    def run(self) -> None:
        root = tk.Tk()
        Overlay(root, self.ui_q)
        self.ui_q.put(("state", ("loading", "Iniciando…")))
        icon = self.build_icon()
        icon.run_detached()
        threading.Thread(target=self.worker, daemon=True).start()
        root.mainloop()
        self.quit()


def main() -> None:
    load_config()
    logging.basicConfig(filename=LOG_PATH, level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        ctypes_dpi()
    except Exception:
        pass
    Assistant().run()


def ctypes_dpi() -> None:
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(2)


if __name__ == "__main__":
    main()
