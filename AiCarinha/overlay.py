"""Indicador no canto da tela: logo do Ai Carinha mostrando o estado.
Janela sem foco e transparente a cliques (não atrapalha a digitação no Claude)."""
import ctypes
import math
import os
import queue
import sys
import time
import tkinter as tk
from typing import Optional

from PIL import Image, ImageDraw, ImageTk

BG = "#121212"
FG = "#f2f2f2"
MUTED = "#9a9a9a"
STATES = {
    #            cor        título             ativo
    "loading":   ("#f0b400", "Carregando…",     True),
    "idle":      ("#5a5a5a", "",                False),
    "armed":     ("#3b82f6", "Pode falar",      True),
    "listening": ("#22c55e", "Ouvindo…",        True),
    "thinking":  ("#f0b400", "Entendendo…",     True),
    "working":   ("#3b82f6", "Executando",      True),
    "done":      ("#22c55e", "Feito",           True),
    "error":     ("#ef4444", "Não deu certo",   True),
    "paused":    ("#5a5a5a", "Pausado",         True),
}
HOLD_S = {"done": 1.6, "error": 3.0}      # volta ao ocioso depois disso
SIZE = 76            # área do logo
CARD_W = 320
MARGIN = 16
FRAME_MS = 33


def resource(name: str) -> Optional[str]:
    """Logo: %APPDATA%\\AiCarinha\\logo.png tem prioridade sobre o embutido."""
    user = os.path.join(os.environ.get("APPDATA", ""), "AiCarinha", name)
    if os.path.isfile(user):
        return user
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(base, "assets", name)
    return path if os.path.isfile(path) else None


def _placeholder(px: int) -> Image.Image:
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, px - 1, px - 1), fill=(240, 240, 240, 255))
    d.ellipse((px * .28, px * .36, px * .40, px * .48), fill=(18, 18, 18, 255))
    d.ellipse((px * .60, px * .36, px * .72, px * .48), fill=(18, 18, 18, 255))
    d.arc((px * .28, px * .40, px * .72, px * .76), 20, 160, fill=(18, 18, 18, 255), width=max(2, px // 16))
    return img


class Overlay:
    def __init__(self, root: tk.Tk, events: "queue.Queue") -> None:
        self.root = root
        self.events = events
        self.state = "loading"
        self.state_since = time.monotonic()
        self.text = ""
        self.level = 0.0
        self.angle = 0.0

        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.94)
        root.configure(bg=BG)
        self.canvas = tk.Canvas(root, width=CARD_W, height=SIZE + 12, bg=BG,
                                highlightthickness=0, bd=0)
        self.canvas.pack()

        self._load_logo()
        self._place(compact=False)
        root.update_idletasks()
        self._win32_style()
        self._tick()

    # ---------- janela ----------
    def _hwnd(self) -> int:
        return ctypes.windll.user32.GetParent(self.root.winfo_id())

    def _win32_style(self) -> None:
        if sys.platform != "win32":
            return
        try:
            hwnd = self._hwnd()
            GWL_EXSTYLE = -20
            ex = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            # sem foco | fora da barra de tarefas | sempre no topo | transparente a cliques
            ex |= 0x08000000 | 0x00000080 | 0x00000008 | 0x00080000 | 0x00000020
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex)
            pref = ctypes.c_int(2)  # cantos arredondados (Windows 11)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
        except Exception:
            pass

    def _work_area(self):
        if sys.platform == "win32":
            rect = (ctypes.c_long * 4)()
            if ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0):
                return rect[0], rect[1], rect[2], rect[3]
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _place(self, compact: bool) -> None:
        w = SIZE + 12 if compact else CARD_W
        h = SIZE + 12
        _, _, right, bottom = self._work_area()
        self.root.geometry(f"{w}x{h}+{right - w - MARGIN}+{bottom - h - MARGIN}")
        self.compact = compact

    # ---------- logo ----------
    def _load_logo(self) -> None:
        path = resource("logo.png")
        try:
            src = Image.open(path).convert("RGBA") if path else _placeholder(256)
        except Exception:
            src = _placeholder(256)
        bbox = src.getbbox()
        if bbox:
            src = src.crop(bbox)
        self.frames = {}
        for px in range(36, 53, 2):          # tamanhos para "respirar"
            img = src.copy()
            img.thumbnail((px, px), Image.LANCZOS)
            bg = Image.new("RGBA", img.size, BG)
            frame = Image.alpha_composite(bg, img)
            dim = Image.blend(Image.new("RGBA", img.size, BG), frame, 0.45)
            self.frames[px] = (ImageTk.PhotoImage(frame), ImageTk.PhotoImage(dim))

    # ---------- eventos ----------
    def _drain(self) -> None:
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "state":
                    state, text = value
                    if state != self.state:
                        self.state = state
                        self.state_since = time.monotonic()
                    if text is not None:
                        self.text = text
                elif kind == "level":
                    self.level = max(self.level, min(1.0, value))
                elif kind == "quit":
                    self.root.destroy()
                    return
        except queue.Empty:
            pass

    # ---------- desenho ----------
    def _tick(self) -> None:
        try:
            self._drain()
        except tk.TclError:
            return
        if not self.root.winfo_exists():
            return
        now = time.monotonic()
        hold = HOLD_S.get(self.state)
        if hold and now - self.state_since > hold:
            self.state, self.text, self.state_since = "idle", "", now
        color, title, active = STATES[self.state]

        if self.compact == active:
            self._place(compact=not active)
            self.root.attributes("-alpha", 0.94 if active else 0.55)

        c = self.canvas
        c.delete("all")
        cx = cy = (SIZE + 12) / 2
        r = SIZE / 2 - 4
        t = now - self.state_since

        # anel
        if self.state in ("thinking", "working", "loading"):
            speed = 360 if self.state == "working" else 240
            self.angle = (self.angle + speed * FRAME_MS / 1000) % 360
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline="#2a2a2a", width=4)
            c.create_arc(cx - r, cy - r, cx + r, cy + r, start=-self.angle, extent=100,
                         style="arc", outline=color, width=4)
        elif self.state == "listening":
            rr = r + 2 * self.level
            c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, outline=color, width=3 + 3 * self.level)
        elif self.state == "armed":
            a = 0.5 + 0.5 * math.sin(t * 6)
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=2 + 3 * a)
        elif self.state in ("done", "error"):
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=4)
        else:
            c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=color, width=2)

        # rosto (logo): respira, reage à voz, treme no erro
        if self.state == "listening":
            px = 40 + int(12 * self.level)
        elif self.state in ("thinking", "working", "loading"):
            px = 44 + int(4 * (0.5 + 0.5 * math.sin(t * 5)))
        elif self.state == "armed":
            px = 48
        else:
            px = 44 + int(2 * (0.5 + 0.5 * math.sin(t * 1.5)))
        px -= px % 2
        px = min(max(px, 36), 52)
        dx = 4 * math.sin(t * 40) * max(0.0, 1 - t / 0.4) if self.state == "error" else 0
        img_on, img_dim = self.frames[px]
        c.create_image(cx + dx, cy, image=img_on if active else img_dim)
        self.level *= 0.80

        # texto
        if active:
            x = SIZE + 22
            c.create_text(x, cy - 11, text=title, anchor="w", fill=color,
                          font=("Segoe UI Semibold", 12))
            sub = self.text if len(self.text) <= 34 else self.text[:33] + "…"
            c.create_text(x, cy + 12, text=sub, anchor="w", fill=MUTED, font=("Segoe UI", 10))

        # mantém no topo sem pegar foco
        if int(now) % 3 == 0:
            try:
                self.root.attributes("-topmost", True)
            except tk.TclError:
                return
        self.root.after(FRAME_MS, self._tick)
