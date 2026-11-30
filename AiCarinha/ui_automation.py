"""Automação de janelas sem área de transferência.
Texto é digitado via SendInput (KEYEVENTF_UNICODE), só em janelas da allowlist."""
import ctypes
import logging
import os
import subprocess
import time
import urllib.parse
from ctypes import wintypes
from typing import List, Optional

import psutil

log = logging.getLogger(__name__)
user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
SW_RESTORE = 9
VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D,
      "tab": 0x09, "esc": 0x1B}
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


# ---------- teclado ----------
def _send(inputs: List[INPUT]) -> None:
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    return INPUT(type=INPUT_KEYBOARD, u=_INPUTUNION(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))


def type_text(text: str, delay: float = 0.004) -> None:
    text = text.replace("\r", " ").replace("\n", " ")
    data = text.encode("utf-16-le")
    for i in range(0, len(data), 2):
        unit = int.from_bytes(data[i:i + 2], "little")
        _send([_key(scan=unit, flags=KEYEVENTF_UNICODE),
               _key(scan=unit, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)])
        time.sleep(delay)


def press_hotkey(combo: str) -> None:
    vks = []
    for part in combo.lower().split("+"):
        part = part.strip()
        vks.append(VK[part] if part in VK else ord(part.upper()))
    _send([_key(vk) for vk in vks] + [_key(vk, flags=KEYEVENTF_KEYUP) for vk in reversed(vks)])


# ---------- janelas ----------
def _pid_name(pid: int) -> str:
    try:
        return psutil.Process(pid).name().lower()
    except Exception:
        return ""


def _window_pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def find_window(process_name: str) -> Optional[int]:
    target = process_name.lower()
    pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == target}
    if not pids:
        return None
    found: List[int] = []

    def cb(hwnd, lparam):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            if _window_pid(hwnd) in pids:
                found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found[0] if found else None


def activate(hwnd: int, timeout: float = 2.0) -> bool:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    # Toque em ALT libera o SetForegroundWindow para processos em segundo plano
    _send([_key(VK["alt"]), _key(VK["alt"], flags=KEYEVENTF_KEYUP)])
    user32.SetForegroundWindow(hwnd)
    end = time.time() + timeout
    while time.time() < end:
        if user32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.05)
    return False


def foreground_title() -> str:
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def foreground_process() -> str:
    hwnd = user32.GetForegroundWindow()
    return _pid_name(_window_pid(hwnd)) if hwnd else ""


def wait_window(process_name: str, timeout: float) -> Optional[int]:
    end = time.time() + timeout
    while time.time() < end:
        hwnd = find_window(process_name)
        if hwnd:
            return hwnd
        time.sleep(0.5)
    return None


# ---------- ações ----------
class Automator:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.allowed = {p.lower() for p in cfg["allowed_processes"]}

    def _guard(self) -> bool:
        proc = foreground_process()
        if proc not in self.allowed:
            log.warning("Bloqueado: janela em foco '%s' fora da allowlist", proc)
            return False
        return True

    def _path(self, key: str) -> str:
        return os.path.expandvars(self.cfg[key])

    # Claude
    def open_claude(self) -> Optional[int]:
        hwnd = find_window("claude.exe")
        if not hwnd:
            path = self._path("claude_path")
            if not os.path.isfile(path):
                log.error("Claude Desktop não encontrado: %s", path)
                return None
            subprocess.Popen([path])
            hwnd = wait_window("claude.exe", 25)
            time.sleep(2)
        if hwnd and activate(hwnd):
            return hwnd
        log.error("Não consegui focar o Claude Desktop")
        return None

    def _focus_claude_input(self, hwnd: int) -> bool:
        try:
            import uiautomation as auto
            win = auto.ControlFromHandle(hwnd)
            for cmp in (
                lambda c, d: "ProseMirror" in (c.ClassName or ""),
                lambda c, d: c.ControlTypeName == "EditControl",
            ):
                ctrl = win.Control(searchDepth=60, Compare=cmp)
                if ctrl.Exists(maxSearchSeconds=2):
                    ctrl.SetFocus()
                    return True
        except Exception:
            log.exception("UI Automation falhou ao achar o campo do chat")
        return False

    def send_to_claude(self, text: str, new_chat: bool = False) -> bool:
        hwnd = self.open_claude()
        if not hwnd:
            return False
        if new_chat:
            press_hotkey(self.cfg["claude_new_chat_hotkey"])
            time.sleep(1.0)
        if not self._focus_claude_input(hwnd):
            log.warning("Campo do chat não localizado; digitando no foco atual")
        if not text:
            return True
        if not self._guard():
            return False
        type_text(text)
        if self.cfg.get("auto_send", True):
            time.sleep(0.15)
            press_hotkey("enter")
        return True

    def press_enter_claude(self) -> bool:
        hwnd = self.open_claude()
        if hwnd and self._guard():
            press_hotkey("enter")
            return True
        return False

    # Chrome / Gemini / pesquisa
    def _chrome(self) -> Optional[str]:
        candidates = [
            self._path("chrome_path"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ]
        return next((p for p in candidates if os.path.isfile(p)), None)

    def open_url(self, url: str) -> bool:
        chrome = self._chrome()
        if not chrome:
            log.error("Chrome não encontrado")
            return False
        subprocess.Popen([chrome, url])
        return True

    def gemini(self, prompt: str = "") -> bool:
        if not self.open_url(self.cfg["gemini_url"]):
            return False
        if not prompt:
            return True
        end = time.time() + self.cfg.get("gemini_load_wait_s", 10)
        while time.time() < end:
            if foreground_process() == "chrome.exe" and "gemini" in foreground_title().lower():
                break
            time.sleep(0.2)
        time.sleep(1.2)  # campo de texto terminar de montar
        if not self._guard():
            return False
        type_text(prompt)
        time.sleep(0.15)
        press_hotkey("enter")
        return True

    def search(self, query: str) -> bool:
        return self.open_url(self.cfg["search_url"].format(q=urllib.parse.quote_plus(query)))

    # Apps locais (config + Menu Iniciar + Microsoft Store)
    def open_app(self, target: str) -> bool:
        target = os.path.expandvars(target)
        log.info("Abrindo app: %s", target)
        try:
            os.startfile(target)
            return True
        except Exception:
            log.warning("os.startfile falhou para %s; tentando pelo Explorer", target, exc_info=True)
        try:
            # explorer.exe entende shell:AppsFolder\..., protocolos (spotify:) e .lnk
            subprocess.Popen(["explorer.exe", target])
            return True
        except Exception:
            log.exception("Falha ao abrir %s", target)
            return False
