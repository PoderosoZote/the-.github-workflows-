import collections
import logging
import os
import queue
import threading
import time

import numpy as np

from speech_filter import join_segments, utterance_ok

SAMPLE_RATE = 16000
FRAME_MS = 30
FRAME_SAMPLES = SAMPLE_RATE * FRAME_MS // 1000
START_FRAMES = 5        # 150 ms de voz contínua (e alta o bastante) para iniciar
PREROLL_FRAMES = 10     # 300 ms antes do início
MIN_SPEECH_MS = 350

log = logging.getLogger(__name__)


def _rms(frame: bytes) -> float:
    pcm = np.frombuffer(frame, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(pcm * pcm))) / 32768.0 if pcm.size else 0.0


def resolve_device(choice):
    """None = padrão | int = índice | str = trecho do nome do microfone."""
    import sounddevice as sd
    try:
        devices = sd.query_devices()
    except Exception:
        log.exception("Não consegui listar os microfones")
        return None
    inputs = [(i, d["name"]) for i, d in enumerate(devices) if d.get("max_input_channels", 0) > 0]
    log.info("Microfones: %s", "; ".join(f"[{i}] {n}" for i, n in inputs) or "nenhum")
    if choice is None or choice == "":
        try:
            idx = sd.default.device[0]
            log.info("Usando o microfone padrão do Windows: [%s] %s", idx,
                     devices[idx]["name"] if isinstance(idx, int) and idx >= 0 else "?")
        except Exception:
            pass
        return None
    if isinstance(choice, int) or (isinstance(choice, str) and choice.isdigit()):
        return int(choice)
    for i, name in inputs:
        if str(choice).lower() in name.lower():
            log.info("Usando o microfone: [%d] %s", i, name)
            return i
    log.warning("Microfone '%s' não encontrado; usando o padrão", choice)
    return None


class SpeechCapture(threading.Thread):
    """Microfone -> VAD -> trechos de fala (float32) na fila.
    Em pausa o stream é fechado (microfone liberado).
    mute(s): ignora o microfone por um tempo (bipes e execução não viram 'fala')."""

    def __init__(self, out_q: "queue.Queue", aggressiveness: int = 3,
                 silence_ms: int = 600, max_utterance_s: int = 15, on_event=None,
                 min_rms: float = 0.012, device=None) -> None:
        super().__init__(daemon=True)
        self.on_event = on_event or (lambda kind, value=None: None)
        import webrtcvad
        self.vad = webrtcvad.Vad(int(aggressiveness))
        self.out_q = out_q
        self.silence_ms = silence_ms
        self.max_ms = max_utterance_s * 1000
        self.min_rms = float(min_rms)
        self.device = device
        self.paused = threading.Event()
        self.stopped = threading.Event()
        self._mute_until = 0.0

    def mute(self, seconds: float) -> None:
        self._mute_until = max(self._mute_until, time.monotonic() + seconds)

    def mute_exactly(self, seconds: float) -> None:
        self._mute_until = time.monotonic() + seconds

    def run(self) -> None:
        import sounddevice as sd
        device = resolve_device(self.device)
        failures = 0
        while not self.stopped.is_set():
            if self.paused.is_set():
                time.sleep(0.2)
                continue
            try:
                with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=FRAME_SAMPLES,
                                       dtype="int16", channels=1, device=device) as stream:
                    failures = 0
                    self._loop(stream)
            except Exception:
                failures += 1
                log.exception("Erro no microfone (tentativa %d); tentando de novo", failures)
                self.on_event("mic_error")
                if failures >= 3 and device is not None:
                    log.warning("Voltando para o microfone padrão")
                    device = None
                time.sleep(min(10, 2 * failures))

    def _loop(self, stream) -> None:
        pre = collections.deque(maxlen=PREROLL_FRAMES)
        voiced = []
        in_speech = False
        silence = 0
        start_count = 0
        peak = 0.0
        while not self.stopped.is_set() and not self.paused.is_set():
            data, _ = stream.read(FRAME_SAMPLES)
            frame = bytes(data)
            if time.monotonic() < self._mute_until:
                if in_speech:
                    self.on_event("speech_discard")
                pre.clear()
                in_speech, voiced, silence, start_count, peak = False, [], 0, 0, 0.0
                continue
            rms = _rms(frame)
            is_speech = self.vad.is_speech(frame, SAMPLE_RATE) and rms >= self.min_rms * 0.5
            if not in_speech:
                pre.append(frame)
                start_count = start_count + 1 if (is_speech and rms >= self.min_rms) else 0
                if start_count >= START_FRAMES:
                    in_speech, voiced, silence, peak = True, list(pre), 0, rms
                    self.on_event("speech_start")
                continue
            voiced.append(frame)
            peak = max(peak, rms)
            if len(voiced) % 2 == 0:
                self.on_event("level", min(1.0, rms * 12))
            silence = 0 if is_speech else silence + FRAME_MS
            if silence >= self.silence_ms or len(voiced) * FRAME_MS >= self.max_ms:
                speech_ms = len(voiced) * FRAME_MS - silence
                reason = utterance_ok(peak, speech_ms, self.min_rms, MIN_SPEECH_MS)
                if reason is None:
                    # corta o silêncio final: menos áudio = transcrição mais rápida
                    keep = len(voiced) - max(0, silence // FRAME_MS - 5)
                    pcm = np.frombuffer(b"".join(voiced[:keep]), dtype=np.int16)
                    self.out_q.put((time.monotonic(), pcm.astype(np.float32) / 32768.0))
                    self.on_event("speech_end")
                else:
                    log.debug("Fala descartada: %s", reason)
                    self.on_event("speech_discard")
                in_speech, voiced, silence, start_count, peak = False, [], 0, 0, 0.0
                pre.clear()


class Transcriber:
    def __init__(self, model_size: str, device: str, compute_type: str, language: str,
                 prompt: str = "Ai Carinha.", no_speech_threshold: float = 0.6,
                 logprob_threshold: float = -1.0) -> None:
        from faster_whisper import WhisperModel
        threads = max(2, (os.cpu_count() or 4) - 1)
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type,
                                  cpu_threads=threads)
        self.language = language
        # Prompt curto: o antigo listava comandos ("abrir o Gemini...") e o Whisper
        # devolvia esse texto ao ouvir ruído -> o app executava sozinho em loop.
        self.prompt = prompt
        self.nst = no_speech_threshold
        self.lpt = logprob_threshold

    def transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self.model.transcribe(
            audio, language=self.language, beam_size=1, best_of=1, temperature=0.0,
            condition_on_previous_text=False, without_timestamps=True, vad_filter=False,
            initial_prompt=self.prompt or None,
        )
        segs = [(s.text, getattr(s, "no_speech_prob", 0.0), getattr(s, "avg_logprob", 0.0),
                 getattr(s, "compression_ratio", 1.0)) for s in segments]
        text, dropped = join_segments(segs, self.prompt, self.nst, self.lpt)
        if dropped:
            log.info("Ignorado (ruído/alucinação): %s", " | ".join(dropped))
        return text
