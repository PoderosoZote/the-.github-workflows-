"""Filtros puros (sem numpy/Windows) para descartar 'falas fantasmas'.

O Whisper inventa texto quando recebe ruído: "Obrigado.", "Legendas pela
comunidade Amara.org" ou repete o initial_prompt. Era isso que deixava o
Ai Carinha preso em Ouvindo -> Entendendo -> Executando sem ninguém falar.
"""
import re
import unicodedata
from typing import Iterable, Optional, Sequence, Tuple


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


# Frases que o Whisper costuma inventar em silêncio/ruído (já normalizadas)
HALLUCINATIONS = {
    "obrigado", "obrigada", "obrigado a todos", "muito obrigado", "muito obrigada",
    "obrigado por assistir", "obrigada por assistir", "obrigado pela atencao",
    "legendas pela comunidade amara org", "legenda adriana zanotto",
    "inscreva se no canal", "se inscreva no canal", "deixe seu like",
    "tchau", "tchau tchau", "ate a proxima", "ate logo", "ate mais",
    "e ai", "ok", "hum", "hmm", "ah", "eh", "uh", "oi", "ola", "sim", "nao",
    "musica", "risos", "aplausos", "silencio", "som", "legenda",
    "thank you", "thanks for watching", "you", "bye",
}


def is_hallucination(text: str, prompt: str = "") -> bool:
    norm = normalize(text)
    if not norm:
        return True
    if norm in HALLUCINATIONS:
        return True
    # Só pontuação/1 letra ou palavra repetida ("a a a a")
    words = norm.split()
    if len(norm) < 2 or (len(words) >= 3 and len(set(words)) == 1):
        return True
    # Eco do initial_prompt (o Whisper devolve o prompt quando não ouve nada)
    p = normalize(prompt)
    if p and len(words) > 2 and norm == p:
        return True
    return False


Segment = Tuple[str, float, float, float]  # texto, no_speech_prob, avg_logprob, compression_ratio


def keep_segment(no_speech_prob: float, avg_logprob: float, compression_ratio: float,
                 no_speech_threshold: float = 0.6, logprob_threshold: float = -1.0) -> bool:
    """Mesma regra do Whisper original, mais o corte de repetição."""
    if compression_ratio is not None and compression_ratio > 2.4:
        return False
    if no_speech_prob is not None and no_speech_prob > no_speech_threshold:
        # 'sem fala' só derruba se o modelo também estiver inseguro
        if avg_logprob is None or avg_logprob < logprob_threshold:
            return False
    if avg_logprob is not None and avg_logprob < logprob_threshold - 0.5:
        return False
    return True


def join_segments(segments: Iterable[Segment], prompt: str = "",
                  no_speech_threshold: float = 0.6,
                  logprob_threshold: float = -1.0) -> Tuple[str, Sequence[str]]:
    """Devolve (texto aproveitado, lista de trechos descartados)."""
    kept, dropped = [], []
    for text, nsp, lp, cr in segments:
        text = (text or "").strip()
        if not text:
            continue
        if keep_segment(nsp, lp, cr, no_speech_threshold, logprob_threshold):
            kept.append(text)
        else:
            dropped.append(text)
    out = " ".join(kept).strip()
    if out and is_hallucination(out, prompt):
        dropped.append(out)
        out = ""
    return out, dropped


def utterance_ok(peak_rms: float, voiced_ms: int, min_rms: float, min_speech_ms: int) -> Optional[str]:
    """None = mandar transcrever | texto = motivo do descarte."""
    if voiced_ms < min_speech_ms:
        return f"curto demais ({voiced_ms} ms)"
    if peak_rms < min_rms:
        return f"baixo demais (pico {peak_rms:.4f} < {min_rms:.4f})"
    return None
