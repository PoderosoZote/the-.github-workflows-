import collections
import logging
import os
import queue
import threading
import time

import numpy as np

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000
START_FRAMES = 3      # 90 ms de voz contínua para iniciar
PREROLL_FRAMES = 10   # 300 ms antes do início
MIN_SPEECH_MS = 300

log = logging.getLogger(__name__)


class SpeechCapture(threading.Thread):
    """Microfone -> VAD -> trechos de fala (float32) na fila.
    Em pausa o stream é fechado (microfone liberado)."""

    def __init__(self, out_q: "queue.Queue[np.ndarray]", aggressiveness: int = 2,
                 silence_ms: int = 500, max_utterance_s: int = 20, on_event=None) -> None:
        super().__init__(daemon=True)
        self.on_event = on_event or (lambda kind, value=None: None)
        import webrtcvad
        self.vad = webrtcvad.Vad(aggressiveness)
        self.out_q = out_q
        self.silence_ms = silence_ms
        self.max_ms = max_utterance_s * 1000
        self.paused = threading.Event()
        self.stopped = threading.Event()

    def run(self) -> None:
        import sounddevice as sd
        while not self.stopped.is_set():
            if self.paused.is_set():
                time.sleep(0.2)
                continue
            try:
                with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=FRAME_SAMPLES,
                                       dtype="int16", channels=1) as stream:
                    self._loop(stream)
            except Exception:
                log.exception("Erro no microfone; tentando de novo em 3 s")
                time.sleep(3)

    def _loop(self, stream) -> None:
        pre = collections.deque(maxlen=PREROLL_FRAMES)
        voiced = []
        in_speech = False
        silence = 0
        start_count = 0
        while not self.stopped.is_set() and not self.paused.is_set():
            data, _ = stream.read(FRAME_SAMPLES)
            frame = bytes(data)
            is_speech = self.vad.is_speech(frame, SAMPLE_RATE)
            if not in_speech:
                pre.append(frame)
                start_count = start_count + 1 if is_speech else 0
                if start_count >= START_FRAMES:
                    in_speech, voiced, silence = True, list(pre), 0
                    self.on_event("speech_start")
                continue
            voiced.append(frame)
            if len(voiced) % 2 == 0:
                pcm16 = np.frombuffer(frame, dtype=np.int16).astype(np.float32)
                rms = float(np.sqrt(np.mean(pcm16 * pcm16))) / 32768.0
                self.on_event("level", min(1.0, rms * 12))
            silence = 0 if is_speech else silence + FRAME_MS
            if silence >= self.silence_ms or len(voiced) * FRAME_MS >= self.max_ms:
                if len(voiced) * FRAME_MS - silence >= MIN_SPEECH_MS:
                    # corta o silêncio final: menos áudio = transcrição mais rápida
                    keep = len(voiced) - max(0, silence // FRAME_MS - 5)
                    pcm = np.frombuffer(b"".join(voiced[:keep]), dtype=np.int16)
                    self.out_q.put(pcm.astype(np.float32) / 32768.0)
                    self.on_event("speech_end")
                else:
                    self.on_event("speech_discard")
                in_speech, voiced, silence, start_count = False, [], 0, 0
                pre.clear()


class Transcriber:
    def __init__(self, model_size: str, device: str, compute_type: str, language: str) -> None:
        from faster_whisper import WhisperModel
        threads = max(2, (os.cpu_count() or 4) - 1)
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type,
                                  cpu_threads=threads)
        self.language = language

    def transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self.model.transcribe(
            audio, language=self.language, beam_size=1, best_of=1, temperature=0.0,
            condition_on_previous_text=False, without_timestamps=True, vad_filter=False,
            initial_prompt="Ai Carinha, abrir o Gemini, pesquisar, abrir o Spotify, Claude.",
        )
        return " ".join(s.text.strip() for s in segments).strip()
