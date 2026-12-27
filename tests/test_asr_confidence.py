# -*- coding: utf-8 -*-
"""ASR 声学置信度后处理测试。

- 合成 logits 验证 CTC Viterbi 强制对齐与低置信 span 合并（不需要模型文件）；
- 模型存在时再跑一条真实模型测试（缺失时 skip）。
"""
from __future__ import annotations

import pathlib

import numpy as np
import pytest

from app.backend.asr_confidence import CtcConfidenceScorer

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODEL = ROOT / "work" / "model" / "model.int8.onnx"
NOISY_SAMPLE = ROOT / "samples" / "wav" / "21929985646_2tjTB_51_10520.wav"


def _row(chosen: int, prob: float, vocab: int) -> np.ndarray:
    """One frame's log-posteriors: chosen class gets `prob`, rest share the remainder."""
    row = np.full(vocab, (1.0 - prob) / (vocab - 1), dtype=np.float64)
    row[chosen] = prob
    return np.log(row)


def test_ctc_forced_alignment_token_posteriors():
    # token ids [1, 2, 3], V=6. Valid CTC path (extended states 1,1,3,3,5,6,6):
    #   t0-1: token1 (peak 0.9), t2-3: token2 (peak 0.3), t4: token3 (0.95),
    #   t5-6: trailing blank.
    frames = [(1, 0.90), (1, 0.80), (2, 0.30), (2, 0.25), (3, 0.95), (0, 0.99), (0, 0.99)]
    log_probs = np.stack([_row(idx, p, 6) for idx, p in frames])
    ids = np.array([1, 2, 3], dtype=np.int64)
    confs = CtcConfidenceScorer._align(log_probs, ids)
    assert np.allclose(confs, [0.90, 0.30, 0.95], atol=1e-6)


def test_align_works_when_greedy_argmax_differs_from_sherpa_tokens():
    """边界处 argmax 可能不同，但给定 sherpa 的 tokens 仍能得到正确强制对齐。"""
    # token ids [1, 2]; at t2/t3 the argmax is blank (0.55) while the aligned
    # token2 path still gives token2 probability 0.30 (rest: 5 classes * 0.03).
    T = 5
    vocab = 7
    lp = np.zeros((T, vocab), dtype=np.float64)
    for t in range(T):
        if t in (0, 1):
            probs = np.full(vocab, 0.1 / 6); probs[1] = 0.90   # token1 confident
        elif t in (2, 3):
            probs = np.full(vocab, 0.03); probs[0] = 0.55; probs[2] = 0.30  # blank > token2
        else:
            probs = np.full(vocab, 0.02 / 6); probs[0] = 0.98   # trailing blank
        lp[t] = np.log(probs)
    confs = CtcConfidenceScorer._align(lp, np.array([1, 2], dtype=np.int64))
    assert np.allclose(confs, [0.90, 0.30], atol=1e-6)
    assert int(np.argmax(lp[2])) == 0 and int(np.argmax(lp[3])) == 0  # greedy differs


class _FakeSession:
    def __init__(self, log_probs: np.ndarray):
        self.log_probs = log_probs
        self.calls = 0

    def run(self, output_names, feeds):
        assert output_names == ["log_probs"]
        assert feeds["x"].shape == (1, self.log_probs.shape[0], 80)
        assert feeds["x_lens"].tolist() == [self.log_probs.shape[0]]
        self.calls += 1
        return [self.log_probs[None, :, :]]


def test_score_merges_low_confidence_spans_and_threshold(monkeypatch):
    # tokens: 阿 .90 | 姨 .35 | 菜 .20 | 肉 .80 | 伐 .30   (threshold 0.40)
    # 姨+菜 consecutive low -> span "姨菜" (min .20); 伐 -> span "伐" (.30)
    vocab = 7
    frames = [(1, .90), (1, .85), (2, .35), (3, .20), (4, .80), (4, .75), (5, .30), (0, .99), (0, .99)]
    log_probs = np.stack([_row(idx, p, vocab) for idx, p in frames])
    scorer = CtcConfidenceScorer("unused.onnx", "unused.txt", low_conf_threshold=0.40)
    scorer._session = _FakeSession(log_probs)
    scorer._token_to_id = {"阿": 1, "姨": 2, "菜": 3, "肉": 4, "伐": 5}
    monkeypatch.setattr(scorer, "_fbank", lambda samples: np.zeros((len(frames), 80), dtype=np.float32))

    tokens = ["阿", "姨", "菜", "肉", "伐"]
    out = scorer.score(np.zeros(16000, dtype=np.float32), tokens, text="阿姨菜肉伐")
    assert out["confidence"] == pytest.approx(0.51, abs=1e-4)
    assert out["low_conf_spans"] == [
        {"term": "姨菜", "confidence": 0.2},
        {"term": "伐", "confidence": 0.3},
    ]
    # empty tokens -> no confidence, no crash
    assert scorer.score(np.zeros(16000, dtype=np.float32), [], text="") == {
        "confidence": None, "low_conf_spans": []
    }


def test_score_rejects_unknown_token_and_long_audio():
    scorer = CtcConfidenceScorer("unused.onnx", "unused.txt")
    scorer._session = _FakeSession(np.zeros((2, 7)))
    scorer._token_to_id = {"阿": 1}
    with pytest.raises(ValueError):
        scorer.score(np.zeros(16000, dtype=np.float32), ["不存在的token"], text="不存在的token")
    # too many fbank frames -> skip (None) instead of huge memory use
    scorer.max_frames = 10
    scorer._token_to_id = {"阿": 1}
    big = CtcConfidenceScorer("unused.onnx", "unused.txt")
    big._session = _FakeSession(np.zeros((2, 7)))
    big._token_to_id = {"阿": 1}
    big.max_frames = 10
    big._fbank = lambda samples: np.zeros((11, 80), dtype=np.float32)
    assert big.score(np.zeros(16000, dtype=np.float32), ["阿"], text="阿") == {
        "confidence": None, "low_conf_spans": []
    }


@pytest.mark.skipif(not MODEL.exists(), reason="ASR model not downloaded (see work/model/README.md)")
def test_real_wenet_model_confidence_and_spans():
    from app.backend.asr_engine import ASREngine

    engine = ASREngine()
    r = engine.recognize(NOISY_SAMPLE.read_bytes())
    assert r["dialect_text"]
    assert isinstance(r["confidence"], float) and 0.0 < r["confidence"] <= 1.0
    assert isinstance(r["low_conf_spans"], list) and r["low_conf_spans"], "noisy sample should expose low-confidence tokens"
    for span in r["low_conf_spans"]:
        assert span["term"] in r["dialect_text"]
        assert 0.0 < span["confidence"] < 0.4


def test_ctc_candidate_rescoring_prefers_acoustically_supported_alternative(monkeypatch):
    # Original text 阿嘉山河 vs candidate 嘉山河 -> 嘎讪胡.  Logits strongly
    # emit 阿/嘎/讪/胡 so the alternate path must score higher.
    vocab = 9
    token_to_id = {"阿": 1, "嘉": 2, "山": 3, "河": 4, "嘎": 5, "讪": 6, "胡": 7}
    frames = [(1, .92), (5, .90), (6, .90), (7, .92), (0, .99), (0, .99)]
    log_probs = np.stack([_row(idx, p, vocab) for idx, p in frames])
    scorer = CtcConfidenceScorer("unused.onnx", "unused.txt")
    scorer._session = _FakeSession(log_probs)
    scorer._token_to_id = token_to_id
    monkeypatch.setattr(scorer, "_fbank", lambda samples: np.zeros((len(frames), 80), dtype=np.float32))

    text = "阿嘉山河"
    cand = {"from": "嘉山河", "to": "嘎讪胡", "start": 1, "end": 4, "similarity": 1.0}
    out = scorer.score(np.zeros(16000, dtype=np.float32), list("阿嘉山河"), text=text,
                       candidates=[cand])
    rescored = out["acoustic_candidates"]
    assert len(rescored) == 1
    assert rescored[0]["to"] == "嘎讪胡"
    assert rescored[0]["acoustic_delta"] > 0.02
    assert rescored[0]["acoustic_support"] == "support"

    # A candidate that would replace 嘉山河 with something acoustically absent
    # is judged "against"; unknown/unalignable candidates are skipped silently.
    bad = {"from": "嘉山河", "to": "阿嘉山", "start": 1, "end": 4}
    unknown = {"from": "嘉山河", "to": "龘靐", "start": 1, "end": 4}
    out2 = scorer.score(np.zeros(16000, dtype=np.float32), list("阿嘉山河"), text=text,
                        candidates=[bad, unknown])
    assert [c["to"] for c in out2["acoustic_candidates"]] == ["阿嘉山"]
    assert out2["acoustic_candidates"][0]["acoustic_support"] == "against"
