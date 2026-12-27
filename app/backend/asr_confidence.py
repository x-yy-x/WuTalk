# -*- coding: utf-8 -*-
"""CTC token-level acoustic confidence for the WenetSpeech-Wu Conformer CTC export.

Background: sherpa-onnx 2.0.4 returns tokens/timestamps for the Wenet CTC model, but
its ``ys_log_probs`` is empty for this export. The exported ONNX graph does output
``log_probs [N, T, V]``, so we recompute the exact fbank features (kaldi-native-fbank,
the same library sherpa-onnx uses; normalize_samples=True corresponds to scaling the
float waveform by 32768) and run the same ONNX model with onnxruntime. Then we do
CTC Viterbi forced alignment of sherpa's token sequence to obtain per-token posterior
probabilities.

This is a second pass only: sherpa's result remains authoritative for the text,
tokens and timing. If anything fails, the caller keeps ``confidence=None`` and
``low_conf_spans=[]`` instead of guessing.

Output:
- ``confidence``: mean of the aligned peak token posteriors (0..1)
- ``low_conf_spans``: consecutive tokens whose posterior is below the threshold,
  merged into spans with ``term`` + ``confidence`` (the minimum token posterior)

Default threshold is 0.40; override with the ``WUTALK_ASR_LOW_CONF`` env var.
Calibration on the repo's 29 sample wavs / 808 tokens (mean 0.891):
below 0.40 ~= 4.6% of tokens, below 0.60 ~= 11% (too noisy for a confirmation prompt).
"""
from __future__ import annotations

import logging
import os
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
DEFAULT_LOW_CONF = 0.40
MAX_FBANK_FRAMES = 8000  # ~80 s at 10 ms shift; longer audio skips confidence scoring
MAX_SPANS = 12


class CtcConfidenceScorer:
    def __init__(self, model_path, tokens_path, low_conf_threshold: float | None = None,
                 max_frames: int = MAX_FBANK_FRAMES):
        self.model_path = str(model_path)
        self.tokens_path = str(tokens_path)
        if low_conf_threshold is None:
            env = os.environ.get("WUTALK_ASR_LOW_CONF")
            if env:
                try:
                    low_conf_threshold = float(env)
                except ValueError:
                    low_conf_threshold = None
        self.threshold = float(low_conf_threshold if low_conf_threshold is not None else DEFAULT_LOW_CONF)
        self.threshold = min(0.95, max(0.05, self.threshold))
        self.max_frames = int(max_frames)
        self._session = None
        self._token_to_id: dict[str, int] | None = None

    def _ensure(self) -> None:
        if self._session is not None:
            return
        import kaldi_native_fbank  # noqa: F401 - make sure the feature lib is importable
        import onnxruntime as ort

        token_to_id: dict[str, int] = {}
        with open(self.tokens_path, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").rsplit(" ", 1)
                if len(parts) != 2:
                    continue
                term, idx = parts
                token_to_id[term] = int(idx)
        self._token_to_id = token_to_id
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(4, os.cpu_count() or 4)
        opts.inter_op_num_threads = 1
        self._session = ort.InferenceSession(
            self.model_path, sess_options=opts, providers=["CPUExecutionProvider"]
        )

    @staticmethod
    def _fbank(samples: np.ndarray) -> np.ndarray:
        """Reproduce sherpa-onnx's Wenet feature config (verified against its tokens)."""
        import kaldi_native_fbank as knf

        opts = knf.FbankOptions()
        fo = opts.frame_opts
        fo.samp_freq = SAMPLE_RATE
        fo.dither = 0.0
        fo.snip_edges = False
        fo.window_type = "povey"
        opts.mel_opts.num_bins = 80
        opts.mel_opts.low_freq = 20.0
        opts.mel_opts.high_freq = 7600.0
        fb = knf.OnlineFbank(opts)
        # sherpa's normalize_samples=True: float waveform [-1, 1] -> 16-bit PCM scale.
        scaled = (np.asarray(samples, dtype=np.float32) * 32768.0).astype(np.float32)
        fb.accept_waveform(SAMPLE_RATE, scaled)
        fb.input_finished()
        n = fb.num_frames_ready
        if n <= 0:
            return np.zeros((0, 80), dtype=np.float32)
        return np.stack([fb.get_frame(i) for i in range(n)]).astype(np.float32)

    @staticmethod
    def _ctc_best_logprob(log_probs: np.ndarray, ids: np.ndarray) -> float:
        """Total log-probability of the best CTC path for ``ids`` over all frames.

        Used only for *relative* hypothesis comparison on the same audio/logits;
        larger is better.  Returns ``-inf`` for empty inputs.
        """
        T = int(log_probs.shape[0])
        L = int(len(ids))
        if T == 0:
            return float("-inf")
        if L == 0:
            return float(np.sum(log_probs[:, 0]))
        S = 2 * L + 1
        ext = np.zeros(S, dtype=np.int64)
        ext[1::2] = ids
        NEG = -1e30
        dp = np.full(S, NEG, dtype=np.float64)
        dp[0] = float(log_probs[0, 0])
        dp[1] = float(log_probs[0, ids[0]])
        allow_skip = np.zeros(S, dtype=bool)
        allow_skip[2:] = (ext[2:] != 0) & (ext[2:] != ext[:-2])
        for t in range(1, T):
            prev = dp
            from1 = np.empty(S, dtype=np.float64)
            from1[0] = NEG
            from1[1:] = prev[:-1]
            from2 = np.full(S, NEG, dtype=np.float64)
            from2[2:] = prev[:-2]
            from2 = np.where(allow_skip, from2, NEG)
            dp = np.maximum(np.maximum(prev, from1), from2) + log_probs[t, ext]
        return float(max(dp[-2:]))

    def _encode_text(self, text: str) -> np.ndarray | None:
        """Tokenise plain text with the model char vocabulary; None if any char is unknown."""
        assert self._token_to_id is not None
        ids: list[int] = []
        for ch in str(text or ""):
            if ch.isspace():
                continue
            idx = self._token_to_id.get(ch)
            if idx is None:
                return None
            ids.append(idx)
        return np.array(ids, dtype=np.int64) if ids else None

    def _rescore_candidates(
        self,
        log_probs: np.ndarray,
        text: str,
        candidates: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Acoustically re-score text correction candidates with CTC log-likelihood.

        For each candidate replacing ``text[start:end]`` (== ``from``) with ``to``,
        compare the best CTC path log-probability of the original and alternate
        character sequences on the same logits.  ``acoustic_delta`` is the
        difference normalized by frame count; a positive delta means the audio
        supports the candidate.  Candidates that cannot be aligned are skipped.
        """
        if not candidates:
            return []
        orig_ids = self._encode_text(text)
        if orig_ids is None:
            return []
        frames = max(1, int(log_probs.shape[0]))
        orig_lp = self._ctc_best_logprob(log_probs, orig_ids)
        out: list[dict[str, Any]] = []
        for cand in candidates:
            try:
                start, end = int(cand["start"]), int(cand["end"])
            except (KeyError, TypeError, ValueError):
                continue
            frm, to = str(cand.get("from") or ""), str(cand.get("to") or "")
            if not frm or not to or text[start:end] != frm:
                continue
            alt_text = text[:start] + to + text[end:]
            alt_ids = self._encode_text(alt_text)
            if alt_ids is None:
                continue
            alt_lp = self._ctc_best_logprob(log_probs, alt_ids)
            delta = round((alt_lp - orig_lp) / frames, 4)
            if delta > 0.02:
                support = "support"
            elif delta < -0.02:
                support = "against"
            else:
                support = "neutral"
            item = dict(cand)
            item["acoustic_delta"] = delta
            item["acoustic_support"] = support
            out.append(item)
        return out

    @staticmethod
    def _align(log_probs: np.ndarray, ids: np.ndarray) -> np.ndarray:
        """CTC Viterbi forced alignment of ``ids`` against frame log-probs.

        Returns the peak posterior probability of each token over its aligned frames.
        Works even when argmax-greedy decoding of the recomputed logits differs from
        sherpa's tokens at a few borderline positions (the alignment still succeeds).
        """
        T = int(log_probs.shape[0])
        L = int(len(ids))
        if L == 0:
            return np.zeros((0,), dtype=np.float64)
        S = 2 * L + 1
        ext = np.zeros(S, dtype=np.int64)
        ext[1::2] = ids
        NEG = -1e30
        dp = np.full(S, NEG, dtype=np.float64)
        dp[0] = float(log_probs[0, 0])  # blank
        dp[1] = float(log_probs[0, ids[0]])
        back = np.zeros((T, S), dtype=np.int8)
        allow_skip = np.zeros(S, dtype=bool)
        # from state s-2 we may jump only when the current state is a token and it
        # differs from the previous token (the standard CTC skip-blank condition).
        allow_skip[2:] = (ext[2:] != 0) & (ext[2:] != ext[:-2])
        arange = np.arange(S)
        for t in range(1, T):
            prev = dp
            from1 = np.empty(S, dtype=np.float64)
            from1[0] = NEG
            from1[1:] = prev[:-1]
            from2 = np.full(S, NEG, dtype=np.float64)
            from2[2:] = prev[:-2]
            from2 = np.where(allow_skip, from2, NEG)
            stack = np.stack([prev, from1, from2])
            which = np.argmax(stack, axis=0)
            dp = stack[which, arange] + log_probs[t, ext]
            back[t] = which
        # The best path ends either on the last token or its trailing blank.
        state = int(np.argmax(dp[-2:])) + (S - 2)
        path = np.empty(T, dtype=np.int64)
        path[-1] = state
        for t in range(T - 1, 0, -1):
            state -= int(back[t, state])
            path[t - 1] = state
        confs = np.zeros(L, dtype=np.float64)
        for k in range(L):
            frames = np.where(path == 2 * k + 1)[0]
            if frames.size:
                confs[k] = float(np.exp(log_probs[frames, ids[k]]).max())
        return confs

    def score(self, samples: np.ndarray, tokens: list[str], text: str | None = None,
              candidates: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Return {'confidence': float|None, 'low_conf_spans': list[dict]} plus,
        when ``candidates`` are given, acoustic re-scoring under
        ``acoustic_candidates``.

        Raises on unexpected input/shape so the caller can degrade gracefully.
        """
        tokens = list(tokens or [])
        if not tokens:
            return {"confidence": None, "low_conf_spans": []}
        self._ensure()
        assert self._token_to_id is not None
        missing = [t for t in tokens if t not in self._token_to_id]
        if missing:
            raise ValueError(f"tokens not in vocabulary: {missing[:3]}")
        ids = np.array([self._token_to_id[t] for t in tokens], dtype=np.int64)
        feats = self._fbank(samples)
        if feats.shape[0] == 0:
            return {"confidence": None, "low_conf_spans": []}
        if feats.shape[0] > self.max_frames:
            logger.info("audio too long for confidence scoring: %d fbank frames", feats.shape[0])
            return {"confidence": None, "low_conf_spans": []}
        assert self._session is not None
        log_probs = self._session.run(
            ["log_probs"],
            {"x": feats[None, :, :], "x_lens": np.array([feats.shape[0]], dtype=np.int64)},
        )[0][0]
        log_probs = log_probs.astype(np.float64)
        confs = self._align(log_probs, ids)
        confidence = round(float(np.mean(confs)), 4) if confs.size else None
        text = text if text is not None else "".join(tokens)
        spans: list[dict] = []
        i = 0
        while i < len(tokens):
            if confs[i] < self.threshold:
                j = i
                while j + 1 < len(tokens) and confs[j + 1] < self.threshold:
                    j += 1
                term = "".join(tokens[i:j + 1])
                if term and term in text:
                    spans.append({"term": term,
                                  "confidence": round(float(np.min(confs[i:j + 1])), 4)})
                i = j + 1
            else:
                i += 1
        result: dict[str, Any] = {"confidence": confidence, "low_conf_spans": spans[:MAX_SPANS]}
        if candidates:
            result["acoustic_candidates"] = self._rescore_candidates(log_probs, text, candidates)
        return result
