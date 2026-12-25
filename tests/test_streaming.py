# -*- coding: utf-8 -*-
"""准实时流式识别 WebSocket 测试（真实 ASR 模型存在时执行）。"""
from __future__ import annotations

import os

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.backend import asr_service as svc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "samples", "wav", "21929985722_kphda_363_5900.wav")
MODEL = os.path.join(ROOT, "work", "model", "model.int8.onnx")


@pytest.mark.skipif(not os.path.exists(MODEL) or not os.path.exists(SAMPLE), reason="ASR 模型或样例缺失")
def test_ws_stream_partials_and_final(monkeypatch):
    monkeypatch.setattr(svc, "PARTIAL_INTERVAL_S", 0.0)
    monkeypatch.setattr(svc, "PARTIAL_MIN_AUDIO_S", 0.25)
    client = TestClient(svc.app)
    data, sr = sf.read(SAMPLE, dtype="float32")
    assert sr == 16000
    pcm = (data * 32767).astype("<i2").tobytes()
    partials = []
    final = None
    with client.websocket_connect("/ws/asr") as ws:
        for i in range(0, len(pcm), 8000):
            ws.send_bytes(pcm[i:i + 8000])
        ws.send_json({"type": "end"})
        while True:
            msg = ws.receive_json()
            if msg.get("type") == "final":
                final = msg
                break
            if msg.get("type") == "partial":
                partials.append(msg)
    assert final is not None
    asr = final["asr"]
    assert "侬" in asr["dialect_text"] and asr["confidence"] is not None
    assert asr["low_conf_spans"] is not None
    assert partials, "至少应返回一次 partial 字幕"
    # 部分结果非空且来自音频；stable 是 text 的前缀，且长度单调不减
    with_text = [p for p in partials if p.get("text")]
    assert with_text and "侬" in with_text[-1]["text"]
    stable_lens = [len(p.get("stable") or "") for p in partials]
    assert all(stable_lens[i] >= stable_lens[i - 1] for i in range(1, len(stable_lens)))
    for p in partials:
        st = p.get("stable") or ""
        txt = p.get("text", "")
        if st and txt.startswith(st):
            assert p.get("partial") == txt[len(st):]
        elif st:
            # 文本在后段被改写时，稳定前缀保持不变，partial 回退为完整当前文本
            assert p.get("partial") == txt
