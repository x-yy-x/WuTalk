# -*- coding: utf-8 -*-
"""live 模式联调测试：本地替身 ASR / TTS 服务 + 真实的 B 规则服务。

用真实 HTTP（uvicorn 线程）验证 app(8000) 在 live 模式下的下游调用、multipart 上传、
low_conf_spans 透传、B 的 asr.mandarin 合并、TTS 相对地址重写与 wav 代理。
不需要任何模型文件；真实 ASR/TTS 的端到端联调仍需下载模型后手动进行。

运行：
    .venv\\Scripts\\python.exe -m pytest -q tests\\test_app_live.py
"""
from __future__ import annotations

import pathlib
import socket
import threading
import time

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.testclient import TestClient

from app.backend.main import Settings, create_app
from app.backend.understanding_service import app as b_app

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAMPLE_WAV = ROOT / "samples" / "tts_demo" / "food.wav"

CALLS = {"asr": 0, "tts": 0, "tts_text": None, "asr_bytes": 0}

fake_asr = FastAPI()
fake_tts = FastAPI()


@fake_asr.get("/health")
def asr_health():
    return {"status": "ok", "model_exists": True, "loaded": True}


@fake_asr.post("/api/asr")
async def asr_endpoint(request: Request):
    form = await request.form()
    upload = form.get("file")
    data = await upload.read() if upload is not None else b""
    CALLS["asr"] += 1
    CALLS["asr_bytes"] = len(data)
    return {
        "asr": {
            "dialect_text": "请问有 gang 豆炒肉伐？",
            "normalized_text": "请问有 gang 豆炒肉伐？",
            "language": "shanghainese",
            "confidence": None,
            "low_conf_spans": [{"term": "gang 豆", "confidence": 0.55}],
            "duration_s": 2.5,
            "timing_ms": 111.0,
            "rtf": 0.04,
            "tokens": [],
            "filename": getattr(upload, "filename", None),
        },
        "understanding": None,
        "generation": None,
        "error": None,
    }


@fake_tts.get("/health")
def tts_health():
    return {"status": "ok", "loaded": True, "model_dir_exists": True}


@fake_tts.post("/api/tts")
async def tts_endpoint(request: Request):
    body = await request.json()
    CALLS["tts"] += 1
    CALLS["tts_text"] = body.get("wu_text")
    return {"tts_audio_url": "/api/tts/files/fake.wav", "timing_ms": 123.0, "duration_s": 3.84, "error": None}


@fake_tts.get("/api/tts/files/{name}")
def tts_file(name: str):
    if name == "fake.wav":
        return Response(SAMPLE_WAV.read_bytes(), media_type="audio/wav")
    return JSONResponse(status_code=404, content={"error": {"code": "NOT_FOUND", "message": "no such file"}})


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class UvicornThread:
    def __init__(self, app, port: int):
        config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.time() + 15
        while not self.server.started:
            if not self.thread.is_alive():
                raise RuntimeError("uvicorn thread exited during startup")
            if time.time() > deadline:
                raise RuntimeError("uvicorn thread start timeout")
            time.sleep(0.03)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join(timeout=8)
        return False


def test_live_pipeline_with_stub_asr_tts_and_real_b(tmp_path, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("WUTALK_LLM_BASE_URL", raising=False)
    asr_port, tts_port, b_port = _free_port(), _free_port(), _free_port()
    settings = Settings(
        mode="live",
        db_path=tmp_path / "live.db",
        runtime_dir=tmp_path / "runtime",
        asr_url=f"http://127.0.0.1:{asr_port}",
        b_url=f"http://127.0.0.1:{b_port}",
        tts_url=f"http://127.0.0.1:{tts_port}",
        asr_timeout=8.0, b_timeout=8.0, tts_timeout=8.0,
    )
    with UvicornThread(fake_asr, asr_port), UvicornThread(fake_tts, tts_port), UvicornThread(b_app, b_port):
        with TestClient(create_app(settings)) as c:
            health = c.get("/api/health").json()
            assert health["mode"] == "live"
            assert health["status"] == "ok"
            assert all(svc["reachable"] for svc in health["services"].values()), health

            # 1) 对方说沪语：上传音频 -> 替身 ASR -> 真实 B 理解（low_conf_spans 透传）
            wav = SAMPLE_WAV.read_bytes()
            r = c.post(
                "/api/dialogue/turn",
                files={"file": ("fake.wav", wav, "audio/wav")},
                data={"speaker": "other"},
            )
            d = r.json()
            assert r.status_code == 200
            assert d["error"] is None, d["error"]
            assert CALLS["asr"] == 1 and CALLS["asr_bytes"] == len(wav)
            assert d["asr"]["dialect_text"] == "请问有 gang 豆炒肉伐？"
            assert d["asr"]["low_conf_spans"] == [{"term": "gang 豆", "confidence": 0.55}]
            assert d["asr"].get("mock") is None
            # 真实 B 收到低置信词与原始转写：候选纠错把 gang 豆 直接转为豇豆
            u = d["understanding"]
            assert u["needs_confirmation"] is False
            assert "豇豆" in d["text"] and "豇豆" in d["asr"]["corrected_text"]
            corr = d["asr"]["corrections"]
            assert corr and corr[0]["applied"] is True and corr[0]["to"] == "豇豆炒肉"
            assert "豇豆炒肉" in u["entities"]["food"]
            # B 返回的 asr.mandarin 已合并进现有 ASR 对象
            assert d["asr"]["mandarin"]
            assert d["generation"] is None
            assert d["mode"] in {"rules", "rules_fallback"}

            # 2) 我说普通话：文字 -> 真实 B 翻译 -> 替身 TTS -> 8000 同源地址 + wav 代理
            r2 = c.post("/api/dialogue/turn", json={
                "speaker": "me", "text": "这个小笼多少钱一份？", "style": "polite",
                "session_id": d["session_id"],
            })
            d2 = r2.json()
            assert d2["error"] is None, d2["error"]
            gen = d2["generation"]
            assert "几钿" in gen["wu_text"] and "小笼" in gen["wu_text"]
            assert gen["style"] == "polite"
            assert d2["asr"] is None

            t = c.post("/api/tts", json={"wu_text": gen["wu_text"], "style": "polite", "turn_id": d2["turn_id"]})
            td = t.json()
            assert t.status_code == 200 and td["error"] is None, td
            assert CALLS["tts"] == 1 and CALLS["tts_text"] == gen["wu_text"]
            assert td["tts_audio_url"] == "/api/tts/files/fake.wav"  # 改写到 8000 的同源地址
            assert td["duration_s"] == 3.84
            audio = c.get(td["tts_audio_url"])
            assert audio.status_code == 200
            assert audio.headers["content-type"].startswith("audio/wav")
            assert audio.content == wav

            hist = c.get("/api/history", params={"session_id": d["session_id"]}).json()
            assert len(hist["turns"]) == 2
            assert hist["turns"][0]["asr"]["low_conf_spans"][0]["term"] == "gang 豆"
            assert hist["turns"][1]["generation"]["tts_audio_url"] == "/api/tts/files/fake.wav"

            # TTS 缓存：相同（语气, 文本）第二次直接命中缓存，不再调用替身 TTS
            t_again = c.post("/api/tts", json={"wu_text": gen["wu_text"], "style": "polite"}).json()
            assert t_again["cached"] is True
            assert t_again["tts_audio_url"] == td["tts_audio_url"]
            assert CALLS["tts"] == 1

            # 3) 独立翻译接口在 live 模式下也走真实 B
            tr = c.post("/api/translate", json={"text": "谢谢你！", "direction": "cmn2wu", "style": "polite"})
            assert tr.status_code == 200
            trd = tr.json()
            assert trd["error"] is None
            assert trd["translation"] and trd["mode"] in {"rules", "llm", "rules_fallback"}

            # 4) UC-06 小结走真实 B（测试进程未配 LLM → 规则兜底统计）
            sm = c.post("/api/summary", json={"session_id": d["session_id"]})
            assert sm.status_code == 200
            smd = sm.json()
            assert smd["error"] is None and smd["turns_used"] == 2
            assert "共 2 轮" in smd["summary"]["summary"]
            # 导出返回 live 模式下的真实轮次内容
            md = c.get(f"/api/history/{d['session_id']}/export", params={"format": "md"})
            assert md.status_code == 200 and "豇豆炒肉" in md.text
