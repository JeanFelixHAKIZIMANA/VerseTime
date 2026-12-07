"""Speech-to-text engines and microphone capture.

Engines (all run fully offline once the model files are on disk):
  * "whisper"  - faster-whisper (CTranslate2). Use a Kinyarwanda fine-tune,
                 e.g. Sunbird/faster-whisper-51-african-languages (accurate,
                 wants a GPU or a fast CPU) or a converted whisper-small
                 Kinyarwanda model (light, runs on a modest laptop CPU).
  * "onnx"     - onnx-asr with an exported NVIDIA NeMo Kinyarwanda Conformer
                 (stt_rw_conformer_ctc_large, ~120M params, fast on CPU).
  * "sunbird"  - ONLINE: Sunbird AI speech API (same Whisper model family,
                 Kinyarwanda = "kin"). Needs internet and a Sunbird token.
  * "google"   - ONLINE: Google Cloud Speech-to-Text v2, rw-RW (eu region).
                 Needs internet, a Google Cloud project and credentials.
  * "none"     - no speech; type or paste text in the operator screen.
"""
from __future__ import annotations

import json
import logging
import queue
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np

log = logging.getLogger("umurongo.asr")
SAMPLE_RATE = 16000


class Engine:
    name = "base"

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> str:  # float32 mono 16 kHz
        raise NotImplementedError


class WhisperEngine(Engine):
    name = "whisper"

    def __init__(self, model: str, device: str = "auto", compute_type: str = "int8",
                 language: str | None = "rw", beam_size: int = 1):
        from faster_whisper import WhisperModel  # optional dependency
        self.model = WhisperModel(model, device=device, compute_type=compute_type)
        # Some fine-tunes re-use another language token for Kinyarwanda;
        # they ship a language_map.json (e.g. {"kin": "ps"}).
        lm = Path(model) / "language_map.json"
        if lm.exists():
            mapping = json.loads(lm.read_text())
            language = mapping.get("kin", language)
        self.language = language
        self.beam_size = beam_size

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> str:
        segments, _ = self.model.transcribe(
            audio, language=self.language, beam_size=self.beam_size, vad_filter=False,
            condition_on_previous_text=False, initial_prompt=prompt or None,
        )
        return " ".join(s.text.strip() for s in segments).strip()


class OnnxEngine(Engine):
    name = "onnx"

    def __init__(self, model_type: str, model_dir: str, quantization: str | None = None):
        import onnx_asr  # optional dependency
        self.model = onnx_asr.load_model(model_type, model_dir, quantization=quantization)

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> str:
        out = self.model.recognize(audio, sample_rate=SAMPLE_RATE)
        return out if isinstance(out, str) else str(out)


def wav_bytes(audio: np.ndarray) -> bytes:
    import io
    import wave
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm)
    return buf.getvalue()


class SunbirdEngine(Engine):
    """Online: https://docs.sunbird.ai (POST /tasks/audio/transcriptions)."""
    name = "sunbird"
    URL = "https://api.sunbird.ai/tasks/audio/transcriptions"

    def __init__(self, token: str | None, language: str = "kin", timeout: float = 90.0):
        import os

        import httpx
        self.token = token or os.environ.get("SUNBIRD_TOKEN") or os.environ.get("AUTH_TOKEN")
        if not self.token:
            raise RuntimeError("Sunbird token missing: set asr.sunbird_token in data/config.json "
                               "or the SUNBIRD_TOKEN environment variable")
        self.language = language
        self.client = httpx.Client(timeout=timeout)

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> str:
        r = self.client.post(
            self.URL,
            headers={"accept": "application/json", "Authorization": f"Bearer {self.token}"},
            files={"audio": ("speech.wav", wav_bytes(audio), "audio/wav")},
            data={"language": self.language},
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Sunbird HTTP {r.status_code}: {r.text[:300]}")
        return (r.json().get("audio_transcription") or "").strip()


class GoogleEngine(Engine):
    """Online: Google Cloud Speech-to-Text v2. Kinyarwanda (rw-RW) is offered
    in the "eu" location with the "long" and "short" models."""
    name = "google"

    def __init__(self, project: str, location: str = "eu", model: str = "short",
                 language: str = "rw-RW"):
        from google.api_core.client_options import ClientOptions
        from google.cloud.speech_v2 import SpeechClient
        from google.cloud.speech_v2.types import cloud_speech
        self.ts = cloud_speech
        self.client = SpeechClient(client_options=ClientOptions(api_endpoint=f"{location}-speech.googleapis.com"))
        self.recognizer = f"projects/{project}/locations/{location}/recognizers/_"
        self.config = cloud_speech.RecognitionConfig(
            auto_decoding_config=cloud_speech.AutoDetectDecodingConfig(),
            language_codes=[language], model=model)

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> str:
        req = self.ts.RecognizeRequest(recognizer=self.recognizer, config=self.config, content=wav_bytes(audio))
        resp = self.client.recognize(request=req)
        return " ".join(r.alternatives[0].transcript for r in resp.results if r.alternatives).strip()


def make_engine(cfg: dict) -> Engine | None:
    kind = cfg.get("engine", "none")
    if kind == "whisper":
        return WhisperEngine(cfg["whisper_model"], cfg.get("device", "auto"),
                             cfg.get("compute_type", "int8"), cfg.get("language", "rw"),
                             cfg.get("beam_size", 1))
    if kind == "sunbird":
        return SunbirdEngine(cfg.get("sunbird_token"), cfg.get("sunbird_language", "kin"))
    if kind == "google":
        if not cfg.get("google_project"):
            raise RuntimeError("Set asr.google_project in data/config.json")
        return GoogleEngine(cfg["google_project"], cfg.get("google_location", "eu"),
                            cfg.get("google_model", "short"))
    if kind == "onnx":
        return OnnxEngine(cfg.get("onnx_model_type", "nemo-conformer-ctc"), cfg["onnx_model_dir"],
                          cfg.get("onnx_quantization"))
    return None


class SwitchEngine(Engine):
    """Online and offline speech engines behind one switch.

    mode "online":  online only.
    mode "offline": offline only (no internet needed).
    mode "auto":    online, but a piece of speech is done offline whenever the
                    online service fails (e.g. the internet drops).
    """

    def __init__(self, online: Engine | None, offline: Engine | None, mode: str = "auto"):
        self.online, self.offline = online, offline
        self.mode = mode
        self.on_fallback: Callable[[str], None] | None = None

    @property
    def mode(self) -> str:
        return self._mode

    @mode.setter
    def mode(self, m: str) -> None:
        if m == "offline" and not self.offline:
            m = "online"
        if m in ("online", "auto") and not self.online:
            m = "offline"
        if m == "auto" and not self.offline:
            m = "online"
        self._mode = m

    @property
    def name(self) -> str:  # type: ignore[override]
        eng = self.offline if self._mode == "offline" else self.online
        return eng.name if eng else "none"

    def transcribe(self, audio: np.ndarray, prompt: str = "") -> str:
        if self._mode == "offline":
            return self.offline.transcribe(audio, prompt)
        try:
            return self.online.transcribe(audio, prompt)
        except Exception as e:
            if self._mode != "auto" or not self.offline:
                raise
            log.warning("online speech failed (%s); using offline engine", e)
            if self.on_fallback:
                self.on_fallback(f"Internet problem: used offline speech ({e.__class__.__name__})")
            return self.offline.transcribe(audio, prompt)


class Segmenter:
    """Cuts a live audio stream into utterances.

    Speech is detected relative to the room's own noise floor (so quiet
    microphones work too). An utterance ends after `silence_s` of quiet, or
    at `max_s` seconds, so text keeps flowing while the preacher talks.
    """

    def __init__(self, silence_s: float = 0.5, max_s: float = 9.0, min_s: float = 1.0,
                 threshold: float | None = None):
        self.silence_s, self.max_s, self.min_s = silence_s, max_s, min_s
        self.threshold = threshold
        self.noise: float | None = None
        self.buf: list[np.ndarray] = []
        self.voiced = 0.0
        self.quiet = 0.0
        self.total = 0.0

    def _is_speech(self, rms: float) -> bool:
        if self.noise is None:
            self.noise = rms
        # noise floor: falls fast, rises slowly
        if rms < self.noise:
            self.noise = 0.5 * self.noise + 0.5 * rms
        else:
            self.noise = 0.997 * self.noise + 0.003 * rms
        thr = self.threshold or max(0.0006, self.noise * 2.5)
        return rms > thr

    def feed(self, block: np.ndarray) -> np.ndarray | None:
        dur = len(block) / SAMPLE_RATE
        rms = float(np.sqrt(np.mean(block ** 2)) + 1e-9)
        speaking = self._is_speech(rms)
        if speaking or self.buf:
            self.buf.append(block)
            self.total += dur
            if speaking:
                self.voiced += dur
                self.quiet = 0.0
            else:
                self.quiet += dur
        if self.buf and self.quiet >= self.silence_s and self.total >= self.min_s:
            return self._flush(len(self.buf))
        if self.buf and self.total >= self.max_s:
            # Long run of speech: cut at the quietest moment of the last 2.5 s
            # (a gap between words) instead of in the middle of a word.
            n = len(self.buf)
            look = max(1, int(2.5 / dur))
            energies = [float(np.mean(b ** 2)) for b in self.buf[n - look:]]
            cut = n - look + int(np.argmin(energies)) + 1
            return self._flush(cut)
        if self.buf and self.voiced == 0 and self.quiet > 1.0:
            self.buf, self.quiet, self.total = [], 0.0, 0.0
        return None

    def _flush(self, cut: int) -> np.ndarray | None:
        head, rest = self.buf[:cut], self.buf[cut:]
        audio = np.concatenate(head)
        voiced = self.voiced
        block_s = len(head[0]) / SAMPLE_RATE
        self.buf = rest
        self.total = len(rest) * block_s
        self.voiced = self.total
        self.quiet = 0.0
        if voiced >= 0.3:
            return normalize_gain(audio)
        return None


def normalize_gain(audio: np.ndarray, target_peak: float = 0.9) -> np.ndarray:
    """Boost quiet recordings so the speech service hears them clearly."""
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak < 1e-4:
        return audio
    gain = min(target_peak / peak, 300.0)
    return (audio * gain).astype(np.float32)


class Listener:
    """Microphone (or WAV file) -> utterances -> engine -> on_text callback."""

    def __init__(self, engine: Engine, on_text: Callable[[str], None], cfg: dict,
                 prompt_fn: Callable[[], str] | None = None):
        self.engine, self.on_text, self.cfg = engine, on_text, cfg
        self.prompt_fn = prompt_fn or (lambda: "")
        self.q: queue.Queue = queue.Queue()
        self.running = False
        self.level = 0.0
        self.on_error: Callable[[str], None] | None = None
        self.on_status: Callable[[str], None] | None = None
        self._threads: list[threading.Thread] = []
        self._save_lock = threading.Lock()
        self._save_n = 0

    def start(self, wav_path: str | None = None):
        self.running = True
        src = self._wav_loop if wav_path else self._mic_loop
        args = (wav_path,) if wav_path else ()
        self._threads = [threading.Thread(target=src, args=args, daemon=True),
                         threading.Thread(target=self._asr_loop, daemon=True)]
        for t in self._threads:
            t.start()

    def stop(self):
        self.running = False

    def _segmenter(self) -> Segmenter:
        return Segmenter(self.cfg.get("silence_s", 0.5), self.cfg.get("max_segment_s", 9.0),
                         threshold=self.cfg.get("vad_threshold"))

    def _mic_loop(self):
        import sounddevice as sd  # optional dependency
        seg = self._segmenter()
        block = int(SAMPLE_RATE * 0.1)
        dev = resolve_input_device(self.cfg.get("input_device"))
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                            blocksize=block, device=dev) as stream:
            log.info("listening on microphone %s", sd.query_devices(dev, "input")["name"])
            last_log = time.time()
            while self.running:
                data, _ = stream.read(block)
                mono = data[:, 0].copy()
                self.level = float(np.sqrt(np.mean(mono ** 2)))
                utt = seg.feed(mono)
                if utt is not None:
                    self.q.put(utt)
                if time.time() - last_log > 10:
                    log.info("mic level %.4f, noise floor %.4f", self.level, seg.noise or 0)
                    last_log = time.time()

    def _wav_loop(self, path: str):
        """Play a WAV file in real time (for rehearsals and testing)."""
        import wave
        with wave.open(path) as w:
            sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
            raw = w.readframes(w.getnframes())
        dtype = {1: np.int8, 2: np.int16, 4: np.int32}[sw]
        audio = np.frombuffer(raw, dtype=dtype).astype(np.float32) / float(np.iinfo(dtype).max)
        if ch > 1:
            audio = audio.reshape(-1, ch).mean(axis=1)
        if sr != SAMPLE_RATE:
            idx = np.linspace(0, len(audio) - 1, int(len(audio) * SAMPLE_RATE / sr))
            audio = np.interp(idx, np.arange(len(audio)), audio).astype(np.float32)
        seg = self._segmenter()
        block = int(SAMPLE_RATE * 0.1)
        for k in range(0, len(audio), block):
            if not self.running:
                break
            chunk = audio[k:k + block]
            self.level = float(np.sqrt(np.mean(chunk ** 2)))
            utt = seg.feed(chunk)
            if utt is not None:
                self.q.put(utt)
            time.sleep(0.1 if self.cfg.get("wav_realtime", True) else 0)
        self.q.put(np.zeros(SAMPLE_RATE // 2, dtype=np.float32))

    def _asr_loop(self):
        """Send utterances to the engine as they arrive.

        Online engines get several requests in flight at once, so a slow
        reply never holds up the next sentence; results are still delivered
        in the order they were spoken.
        """
        from concurrent.futures import ThreadPoolExecutor
        online = self.engine.name in ("sunbird", "google")
        workers = int(self.cfg.get("parallel_requests") or (4 if online else 1))
        pool = ThreadPoolExecutor(max_workers=max(1, workers))
        pending: "queue.Queue" = queue.Queue()
        threading.Thread(target=self._deliver_loop, args=(pending,), daemon=True).start()
        if online:  # wake the service up so the first sentence is not slow
            pool.submit(self._safe_transcribe, np.zeros(SAMPLE_RATE // 2, dtype=np.float32), quiet=True)
        while self.running:
            try:
                audio = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            if not np.any(audio):
                continue
            log.info("sending %.1fs of audio to %s", len(audio) / SAMPLE_RATE, self.engine.name)
            if self.on_status:
                self.on_status(f"Transcribing {len(audio) / SAMPLE_RATE:.0f}s of speech...")
            pending.put(pool.submit(self._safe_transcribe, audio))
        pool.shutdown(wait=False, cancel_futures=True)

    def _safe_transcribe(self, audio: np.ndarray, quiet: bool = False) -> str | None:
        t0 = time.time()
        try:
            text = self.engine.transcribe(audio, self.prompt_fn())
        except Exception as e:  # keep running during a service (e.g. internet drops)
            if quiet:
                return None
            log.exception("ASR failed")
            if self.on_error:
                self.on_error(f"{e.__class__.__name__}: {e}"[:200])
            return None
        if not quiet:
            log.info("ASR %.1fs audio in %.1fs: %s", len(audio) / SAMPLE_RATE, time.time() - t0, text)
            self._save(audio, text)
        return text

    def _save(self, audio: np.ndarray, text: str) -> None:
        """Keep each piece of speech with its transcript (for testing engines)."""
        folder = self.cfg.get("_recording_dir")
        if not (self.cfg.get("save_audio") and folder):
            return
        try:
            with self._save_lock:
                self._save_n += 1
                n = self._save_n
            d = Path(folder)
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{n:04d}.wav").write_bytes(wav_bytes(audio))
            with open(d / "transcripts.tsv", "a", encoding="utf-8") as f:
                f.write(f"{n:04d}.wav\t{self.engine.name}\t{text.replace(chr(9), ' ')}\n")
        except Exception:
            log.exception("could not save audio")

    def _deliver_loop(self, pending: "queue.Queue"):
        while True:
            fut = pending.get()
            try:
                text = fut.result(timeout=120)
            except Exception:
                continue
            if text:
                self.on_text(text)
            elif text is not None and self.on_status:
                self.on_status("Heard sound but no words came back")


def list_input_devices() -> list[str]:
    import sounddevice as sd
    return [f"{i}: {d['name']}" for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]


def input_device_names() -> list[str]:
    """Sound inputs (microphones, mixer / USB audio interfaces), each name once.
    Windows lists every device once per sound system (MME, WASAPI...): keep the
    default system's entries first."""
    import sounddevice as sd
    try:
        default_api = sd.query_hostapis(sd.default.hostapi)["name"]
    except Exception:
        default_api = None
    devs = [d for d in sd.query_devices() if d["max_input_channels"] > 0]
    devs.sort(key=lambda d: sd.query_hostapis(d["hostapi"])["name"] != default_api)
    out: list[str] = []
    for d in devs:
        if d["name"] not in out and "mapper" not in d["name"].lower():
            out.append(d["name"])
    return out


def resolve_input_device(want):
    """Saved input (a name, an index, or None for the Windows default) -> sounddevice index."""
    if want in (None, "", "default"):
        return None
    if isinstance(want, int) or str(want).isdigit():
        return int(want)
    import sounddevice as sd
    devs = list(enumerate(sd.query_devices()))
    for exact in (True, False):
        for i, d in devs:
            if d["max_input_channels"] > 0 and (d["name"] == want if exact else str(want).lower() in d["name"].lower()):
                return i
    log.warning("sound input %r not found, using the default", want)
    return None
