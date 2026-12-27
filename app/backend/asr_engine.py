# -*- coding: utf-8 -*-
"""ASR engine wrapper around the released WenetSpeech-Wu Conformer-U2pp-Wu
(sherpa-onnx int8 CTC export). CPU inference, ~110-130 ms per utterance."""
import io
import logging
import os
import subprocess
import tempfile
import threading
import time

import numpy as np
import soundfile as sf

from .dialect import clean_text, detect_language, wu_to_mandarin

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DEFAULT_MODEL = os.path.join(ROOT, "work", "model", "model.int8.onnx")
DEFAULT_TOKENS = os.path.join(ROOT, "work", "model", "tokens.txt")
SAMPLE_RATE = 16000

logger = logging.getLogger(__name__)


def _read_audio_bytes(data: bytes):
    """Decode arbitrary audio bytes to 16k mono float32.

    Uses soundfile directly (wav/flac/ogg); falls back to ffmpeg (imageio-ffmpeg
    or a system ffmpeg) for mp3/m4a/webm etc.
    """
    try:
        samples, sr = sf.read(io.BytesIO(data), dtype="float32")
        if samples.ndim > 1:
            samples = samples.mean(axis=1)
    except Exception:
        samples, sr = _read_with_ffmpeg(data)
    if sr != SAMPLE_RATE:
        samples = _resample(samples, sr, SAMPLE_RATE)
    return np.ascontiguousarray(samples, dtype=np.float32)


def _read_with_ffmpeg(data: bytes):
    ffmpeg = None
    try:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        ffmpeg = "ffmpeg"
    with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as fin:
        fin.write(data)
        in_path = fin.name
    wav_path = in_path + ".wav"
    try:
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-i", in_path,
             "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "wav", wav_path],
            check=True, timeout=60,
        )
        samples, sr = sf.read(wav_path, dtype="float32")
        if samples.ndim > 1:
            samples = samples.mean(axis=1)
        return samples, sr
    finally:
        for p in (in_path, wav_path):
            try:
                os.remove(p)
            except OSError:
                pass


def _resample(samples: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out:
        return samples
    try:
        from scipy.signal import resample_poly
        from math import gcd
        g = gcd(sr_in, sr_out)
        return resample_poly(samples, sr_out // g, sr_in // g).astype(np.float32)
    except Exception:
        n_out = int(round(len(samples) * sr_out / sr_in))
        x_old = np.linspace(0, 1, len(samples), endpoint=False)
        x_new = np.linspace(0, 1, n_out, endpoint=False)
        return np.interp(x_new, x_old, samples).astype(np.float32)


class ASREngine:
    """Lazy-loaded singleton recognizer. Thread-safe for sequential use."""

    def __init__(self, model_path: str = None, tokens_path: str = None, num_threads: int = 6):
        self.model_path = model_path or os.environ.get("WUTALK_ASR_MODEL", DEFAULT_MODEL)
        self.tokens_path = tokens_path or os.environ.get("WUTALK_ASR_TOKENS", DEFAULT_TOKENS)
        self.num_threads = int(os.environ.get("WUTALK_ASR_THREADS", num_threads))
        self._rec = None
        self.model_load_ms = None
        self._confidence_scorer = None
        self._confidence_lock = threading.Lock()
        self._confidence_disabled = False
        self._decode_lock = threading.Lock()

    def _ensure(self):
        if self._rec is None:
            if not os.path.exists(self.model_path):
                raise FileNotFoundError(
                    f"ASR model not found: {self.model_path}. "
                    "See work/model/README.md for download instructions."
                )
            import sherpa_onnx
            t0 = time.perf_counter()
            self._rec = sherpa_onnx.OfflineRecognizer.from_wenet_ctc(
                model=self.model_path,
                tokens=self.tokens_path,
                num_threads=self.num_threads,
                sample_rate=SAMPLE_RATE,
                feature_dim=80,
                decoding_method="greedy_search",
                provider="cpu",
            )
            self.model_load_ms = round((time.perf_counter() - t0) * 1000, 1)
        return self._rec

    def _score_confidence(self, samples, tokens, text, candidates=None):
        """Second pass: CTC forced alignment on the ONNX logits -> token posteriors.

        sherpa-onnx's Wenet CTC export does not populate ys_log_probs, so we use
        onnxruntime + the same model file. Any failure keeps confidence=None / [].
        Optional ``candidates`` are re-scored on the same logits (CTC candidate
        selection); a failure still degrades gracefully.
        """
        if self._confidence_disabled:
            return None
        try:
            with self._confidence_lock:
                if self._confidence_scorer is None:
                    from .asr_confidence import CtcConfidenceScorer

                    self._confidence_scorer = CtcConfidenceScorer(self.model_path, self.tokens_path)
                scorer = self._confidence_scorer
            return scorer.score(samples, tokens, text, candidates=candidates)
        except Exception:  # noqa: BLE001 - confidence is best-effort, never break ASR
            logger.warning("ASR confidence scoring unavailable; keeping confidence=null", exc_info=True)
            self._confidence_disabled = True
            return None

    @staticmethod
    def _acoustic_candidates(text: str):
        """Top phonetic correction candidates to verify acoustically with CTC."""
        try:
            from .phonetic import phonetic_candidates
            cands = phonetic_candidates(text, top_k=5) or []
        except Exception:  # noqa: BLE001 - optional layer
            return []
        picked = []
        for c in cands:
            if float(c.get("similarity") or 0) < 0.85:
                continue
            picked.append({"from": c.get("from", ""), "to": c.get("to", ""),
                           "start": c.get("start"), "end": c.get("end"),
                           "similarity": c.get("similarity")})
            if len(picked) >= 3:
                break
        return picked

    def decode_partial(self, samples) -> tuple[str, list[str]]:
        """Quick decode of 16k mono float32 samples for streaming partial results."""
        rec = self._ensure()
        with self._decode_lock:
            stream = rec.create_stream()
            stream.accept_waveform(SAMPLE_RATE, samples)
            rec.decode_stream(stream)
        return stream.result.text, list(getattr(stream.result, "tokens", []) or [])

    def recognize_samples(self, samples, include_mandarin: bool = True) -> dict:
        """Recognize 16k mono float32 samples and return the `asr` block."""
        rec = self._ensure()
        duration = len(samples) / SAMPLE_RATE
        t0 = time.perf_counter()
        with self._decode_lock:
            stream = rec.create_stream()
            stream.accept_waveform(SAMPLE_RATE, samples)
            rec.decode_stream(stream)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        text = stream.result.text
        tokens = list(getattr(stream.result, "tokens", []) or [])
        asr = {
            "dialect_text": text,
            "normalized_text": clean_text(text),
            "language": detect_language(text),
            "confidence": None,  # sherpa-onnx int8 CTC wrapper does not expose token log-probs
            "low_conf_spans": [],
            "duration_s": round(duration, 2),
            "timing_ms": elapsed_ms,
            "rtf": round(elapsed_ms / 1000.0 / duration, 4) if duration > 0 else None,
            "tokens": tokens,
            "acoustic_candidates": [],
        }
        candidates = self._acoustic_candidates(text)
        scored = self._score_confidence(samples, tokens, text, candidates=candidates)
        if scored:
            if scored.get("confidence") is not None:
                asr["confidence"] = scored["confidence"]
            asr["low_conf_spans"] = scored.get("low_conf_spans") or []
            if scored.get("acoustic_candidates"):
                asr["acoustic_candidates"] = scored["acoustic_candidates"]
        if include_mandarin:
            asr["mandarin"] = wu_to_mandarin(text)
        return asr

    def recognize(self, audio_bytes: bytes, include_mandarin: bool = True) -> dict:
        """Recognize audio bytes and return the `asr` block of the API schema."""
        samples = _read_audio_bytes(audio_bytes)
        return self.recognize_samples(samples, include_mandarin=include_mandarin)
