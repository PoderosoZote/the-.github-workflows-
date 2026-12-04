"""Testes da lógica pura (rodam em qualquer SO): python -m pytest tests"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apps import AppCatalog  # noqa: E402
from intent_router import WakeWordGate, route  # noqa: E402
from speech_filter import is_hallucination, join_segments, utterance_ok  # noqa: E402

G = WakeWordGate(["ai carinha"])


def test_wake_variantes():
    for t in ["Ai Carinha, abrir calculadora", "Aí, carinha, abrir calculadora",
              "Ei Karinha abrir calculadora", "Hey carinha, abrir calculadora",
              "A carinha, abrir calculadora", "Aicarinha, abrir calculadora",
              "Carinha, abrir calculadora", "Ok, ai carinha, abrir calculadora",
              "Ai carinha, ai carinha, abrir calculadora"]:
        assert G.find(t) == "abrir calculadora", t


def test_wake_sozinho_arma():
    g = WakeWordGate(["ai carinha"], armed_timeout_s=8)
    assert g.feed("Aí, carinha.", 100.0) == ""
    assert g.feed("abrir o spotify", 103.0) == "abrir o spotify"
    assert g.feed("abrir o spotify", 104.0) is None  # desarmou


def test_sem_wake_ignora():
    for t in ["abrir o gemini", "obrigado por assistir", "eu vou ali comprar pão", "Legendas pela comunidade"]:
        assert G.find(t) is None, t


def test_alucinacoes():
    assert is_hallucination("Obrigado.")
    assert is_hallucination("Legendas pela comunidade Amara.org")
    assert is_hallucination("a a a a")
    assert not is_hallucination("Ai carinha, abrir calculadora")
    text, dropped = join_segments([("Ai carinha", 0.1, -0.3, 1.2), ("abrir o Gemini", 0.9, -1.4, 1.1)])
    assert text == "Ai carinha" and dropped == ["abrir o Gemini"]
    text, _ = join_segments([("Obrigado.", 0.2, -0.4, 1.0)])
    assert text == ""


def test_volume():
    assert utterance_ok(0.002, 800, 0.012, 350)
    assert utterance_ok(0.05, 100, 0.012, 350)
    assert utterance_ok(0.05, 800, 0.012, 350) is None


def _cat():
    c = AppCatalog({"calculadora": "calc.exe", "bloco de notas": "notepad.exe"}, auto_discover=False)
    c.discovered = {"chrome": ("Google Chrome", "chrome.lnk"), "word": ("Word", "word.lnk"),
                    "whatsapp": ("WhatsApp", "shell:AppsFolder\\WA"),
                    "visual studio code": ("Visual Studio Code", "code.lnk"),
                    "spotify": ("Spotify", "shell:AppsFolder\\SP")}
    return c


def test_apps():
    c = _cat()
    assert route("abrir calculadora", c).text == "calc.exe"
    assert route("abre o chrome", c).text == "chrome.lnk"
    assert route("abrir o Google Chrome", c).text == "chrome.lnk"
    assert route("abrir whats", c).text == "shell:AppsFolder\\WA"
    assert route("abrir o spotfai", c).text == "shell:AppsFolder\\SP"
    assert route("abra o visual studio code", c).label == "Visual Studio Code"
    assert route("Spotify", c).kind == "open_app"
    assert route("abrir xpto123", c).kind == "unknown"


def test_compat_dict_e_comandos():
    assert route("abrir calculadora", {"calculadora": "calc.exe"}).text == "calc.exe"
    c = _cat()
    assert route("pesquisar previsão do tempo", c).kind == "search"
    assert route("abrir o Gemini e perguntar quem é você", c).text == "quem é você"
    assert route("abrir o Claude", c).kind == "claude_open"
    assert route("crie um site para a doceria", c).kind == "claude_send"


def test_apps_foneticos():
    c = _cat()
    assert route("abrir o uórd", c).label == "Word"
    assert route("abrir o spotfai", c).label == "Spotify"
    assert route("abrir o uatsap", c).label == "WhatsApp"


def test_wake_sem_falso_positivo():
    for t in ["eu comprei farinha de trigo", "a marinha chegou", "ela caminha devagar",
              "a farinha acabou", "ai que carinha fofa", "olha a sardinha"]:
        assert G.find(t) is None, t


def test_wake_grafias_k():
    for t in ["Ai Karina, abrir calculadora", "Ai, Carina, abrir calculadora",
              "Karinha, abrir calculadora", "Aikarina abrir calculadora"]:
        assert G.find(t) == "abrir calculadora", t
