# -*- coding: utf-8 -*-
"""成员 C 应用后端测试：默认演示模式（不联网、不需要模型文件），以及 live 模式降级。

运行（仓库根目录）:
    .venv\\Scripts\\python.exe -m pytest -q tests/test_app.py
"""
from __future__ import annotations

import pathlib
import time
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.backend.main import Settings, create_app

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAMPLE_WAV = ROOT / "samples" / "tts_demo" / "food.wav"


@pytest.fixture()
def settings(tmp_path):
    return Settings(mode="mock", db_path=tmp_path / "test.db", runtime_dir=tmp_path / "runtime")


@pytest.fixture()
def client(settings):
    app = create_app(settings)
    with TestClient(app) as c:
        yield c


def test_health_mock(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["mode"] == "mock"
    assert data["database"] == "ok"
    assert set(data["services"]) == {"asr", "understanding", "tts"}
    assert all(s["reachable"] for s in data["services"].values())


def test_text_turn_other_and_history(client):
    text = "阿姨，今朝还有豇豆炒肉伐？"
    r = client.post("/api/dialogue/turn", json={"speaker": "other", "text": text})
    assert r.status_code == 200
    d = r.json()
    assert d["error"] is None
    assert d["input_type"] == "text"
    assert d["speaker"] == "other"
    assert d["text"] == text
    assert d["request_id"]
    assert d["turn_id"] and d["session_id"]
    assert d["input_audio_url"] is None
    # 文字输入的沪语也补一个轻量 asr 块，方便统一读取普通话释义
    assert d["asr"]["dialect_text"] == text
    assert "今天" in d["asr"]["mandarin"]
    u = d["understanding"]
    assert u["scene"] == "cafeteria_ordering"
    assert u["intent"] == "询问菜品"
    assert "豇豆炒肉" in u["entities"]["food"]
    assert any(e["term"] == "今朝" and e["meaning"] == "今天" for e in u["explanations"])
    assert u["suggested_response"]
    assert all(e.get("evidence") for e in u["explanations"])
    assert d["generation"] is None
    assert d["mode"] in {"rules", "llm", "rules_fallback"}

    # 会话被保存，标题取首轮文本
    hist = client.get("/api/history", params={"session_id": d["session_id"]}).json()
    assert hist["session"]["title"] == text
    assert len(hist["turns"]) == 1
    t = hist["turns"][0]
    assert t["id"] == d["turn_id"]
    assert t["understanding"]["scene"] == "cafeteria_ordering"
    assert t["error"] is None

    sessions = client.get("/api/history").json()["sessions"]
    assert len(sessions) == 1
    assert sessions[0]["id"] == d["session_id"]
    assert sessions[0]["turn_count"] == 1


def test_candidate_term_needs_confirmation(client):
    r = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "请问有 gang 豆炒肉伐？"})
    d = r.json()
    assert d["error"] is None
    u = d["understanding"]
    assert u["needs_confirmation"] is True
    assert u["confidence"] == "low"
    low_terms = [e["term"] for e in u["explanations"] if e.get("confidence") == "low"]
    assert low_terms, "不确定词应带 low 置信度标注"
    assert "确认" in u["suggested_response"]
    assert d["generation"] is None


def test_audio_turn_multipart_and_media(client):
    wav_bytes = SAMPLE_WAV.read_bytes()
    r = client.post(
        "/api/dialogue/turn",
        files={"file": ("demo.wav", wav_bytes, "audio/wav")},
        data={"speaker": "other"},
    )
    assert r.status_code == 200
    d = r.json()
    assert d["error"] is None
    assert d["input_type"] == "audio"
    # 演示模式按固定顺序返回第一条样例转写
    assert d["asr"]["dialect_text"] == "阿姨，今朝还有豇豆炒肉伐？"
    assert d["asr"].get("mock") is True
    assert d["text"] == d["asr"]["dialect_text"]
    assert d["input_audio_url"] == f"/api/media/{d['turn_id']}"
    media = client.get(d["input_audio_url"])
    assert media.status_code == 200
    assert media.content == wav_bytes
    assert media.headers["content-type"].startswith("audio/")

    # 第二轮录音会循环到第二条样例
    r2 = client.post(
        "/api/dialogue/turn",
        files={"file": ("again.wav", wav_bytes, "audio/wav")},
        data={"speaker": "other", "session_id": d["session_id"]},
    )
    d2 = r2.json()
    assert d2["asr"]["dialect_text"] == "搿个几钿一份？"
    assert d2["error"] is None
    assert len(client.get("/api/history", params={"session_id": d["session_id"]}).json()["turns"]) == 2


def test_me_translate_tts_and_persist(client):
    r = client.post("/api/dialogue/turn", json={
        "speaker": "me", "text": "这个小笼多少钱一份？", "style": "polite",
    })
    d = r.json()
    assert d["error"] is None
    gen = d["generation"]
    assert gen["wu_text"] == "请问，搿个小笼几钿一份？"
    assert gen["style"] == "polite"
    assert gen["needs_confirmation"] is False
    assert gen["tts_audio_url"] is None, "TTS 由前端在用户点击合成时单独调用"
    assert d["understanding"] is None

    t = client.post("/api/tts", json={"wu_text": gen["wu_text"], "turn_id": d["turn_id"]})
    assert t.status_code == 200
    td = t.json()
    assert td["error"] is None
    assert td["tts_audio_url"].startswith("/api/tts/files/")
    assert td.get("mock") is True
    audio = client.get(td["tts_audio_url"])
    assert audio.status_code == 200
    assert audio.headers["content-type"].startswith("audio/wav")
    assert audio.content[:4] == b"RIFF"

    # 音频地址已写回该轮 generation，刷新历史后仍可播放
    hist = client.get("/api/history", params={"session_id": d["session_id"]}).json()
    saved = hist["turns"][0]
    assert saved["generation"]["tts_audio_url"] == td["tts_audio_url"]
    assert saved["generation"]["wu_text"] == gen["wu_text"]

    # 不带 turn_id 的独立合成也可以
    t2 = client.post("/api/tts", json={"wu_text": "谢谢侬"})
    assert t2.status_code == 200
    assert t2.json()["tts_audio_url"].startswith("/api/tts/files/")


def test_translate_proxy(client):
    r = client.post("/api/translate", json={
        "text": "这个小笼多少钱一份？", "direction": "cmn2wu", "style": "polite",
    })
    assert r.status_code == 200
    d = r.json()
    assert d["direction"] == "cmn2wu"
    assert "几钿" in d["translation"]
    assert d["generation"]["wu_text"] == d["translation"]
    assert d["mode"] in {"rules", "llm", "rules_fallback"}

    bad = client.post("/api/translate", json={"text": "你好", "direction": "xx"})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "BAD_DIRECTION"
    # 独立翻译不产生会话历史
    assert client.get("/api/history").json()["sessions"] == []


def test_favorites_and_feedback(client):
    d = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "阿姨，今朝还有豇豆炒肉伐？"}).json()
    entry = next(e for e in d["understanding"]["explanations"] if e["term"] == "今朝")
    payload = {k: entry.get(k) for k in ("term", "meaning", "reading", "example", "scene", "confusable",
                                         "evidence", "confidence")}
    payload["source_turn_id"] = d["turn_id"]

    r = client.post("/api/favorites", json=payload)
    assert r.status_code == 201
    fav = r.json()["favorite"]
    assert fav["term"] == "今朝" and fav["meaning"] == "今天"
    assert fav["evidence"] == entry["evidence"]
    again = client.post("/api/favorites", json=payload)
    assert again.status_code == 200 and again.json()["created"] is False
    assert len(client.get("/api/favorites").json()["favorites"]) == 1

    lex = client.get("/api/lexicon/" + quote("今朝")).json()
    assert lex["entry"]["meaning"] == "今天"
    assert lex["favorited"] is True

    assert client.delete(f"/api/favorites/{fav['id']}").json()["ok"] is True
    assert client.get("/api/favorites").json()["favorites"] == []
    assert client.delete(f"/api/favorites/{fav['id']}").status_code == 404

    # 纠错反馈：记录并回写到该轮的 corrected_text
    after = "阿姨，今天还有豇豆炒肉吗？"
    fb = client.post("/api/feedback", json={"utt_id": d["turn_id"], "before": d["text"], "after": after})
    assert fb.status_code == 200 and fb.json()["ok"] is True
    hist = client.get("/api/history", params={"session_id": d["session_id"]}).json()
    assert hist["turns"][0]["corrected_text"] == after
    assert hist["turns"][0]["asr"]["dialect_text"] == d["text"], "原始转写保留，纠正另存"
    # 纠正后的文本会作为下一轮的上下文
    assert client.post("/api/feedback", json={"utt_id": "t_missing", "before": "x", "after": "y"}).status_code == 404


def test_lexicon_scenarios_and_validation(client):
    lex = client.get("/api/lexicon/" + quote("今朝"))
    assert lex.status_code == 200
    entry = lex.json()["entry"]
    assert entry["meaning"] == "今天" and entry["reading"]
    assert entry["evidence"] == ["lexicon:今朝"]
    assert client.get("/api/lexicon/不存在的词").status_code == 404

    search = client.get("/api/lexicon", params={"q": "今天", "limit": 10}).json()
    assert search["total"] >= 1 and len(search["entries"]) <= 10
    assert client.get("/api/lexicon").json()["total"] >= 100

    sc = client.get("/api/scenarios").json()["scenarios"]
    assert set(sc) == {"cafeteria_ordering", "community_service", "family", "general"}
    assert sc["cafeteria_ordering"]["name"] == "食堂点餐"

    assert client.post("/api/dialogue/turn", json={"speaker": "other", "text": "  "}).json()["error"]["code"] == "EMPTY_INPUT"
    assert client.post("/api/dialogue/turn", json={"speaker": "xxx", "text": "侬好"}).json()["error"]["code"] == "BAD_SPEAKER"
    assert client.post("/api/dialogue/turn", json={"speaker": "other", "style": "xx", "text": "侬好"}).json()["error"]["code"] == "BAD_STYLE"
    too_long = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "啊" * 501})
    assert too_long.status_code == 422 and too_long.json()["error"]["code"] == "TEXT_TOO_LONG"
    missing = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "侬好", "session_id": "s_nope"})
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "SESSION_NOT_FOUND"
    # 非法文件名/路径不会被接受
    assert client.get("/api/tts/files/..%2Fsecret.wav").status_code in {400, 404}
    assert client.get("/api/tts/files/not-there.wav").status_code == 404


def test_delete_session_cleans_audio(client, settings):
    wav_bytes = SAMPLE_WAV.read_bytes()
    d = client.post(
        "/api/dialogue/turn",
        files={"file": ("demo.wav", wav_bytes, "audio/wav")},
        data={"speaker": "other"},
    ).json()
    sid = d["session_id"]
    uploads = settings.runtime_dir / "uploads"
    assert any(uploads.iterdir())
    assert client.delete(f"/api/history/{sid}").json()["ok"] is True
    assert client.get("/api/history", params={"session_id": sid}).status_code == 404
    assert client.get("/api/history").json()["sessions"] == []
    assert not any(uploads.iterdir()), "删除会话应同时清理上传的音频"
    assert client.delete(f"/api/history/{sid}").status_code == 404


def test_live_tts_fails_fast_when_service_down(tmp_path):
    """TTS 读超时很长（65s）时，连接超时仍应收紧，避免按钮空转一分钟。"""
    s = Settings(
        mode="live", db_path=tmp_path / "fast.db", runtime_dir=tmp_path / "runtime",
        asr_url="http://127.0.0.1:9", b_url="http://127.0.0.1:9", tts_url="http://127.0.0.1:9",
        tts_timeout=65.0,
    )
    with TestClient(create_app(s)) as c:
        started = time.perf_counter()
        r = c.post("/api/tts", json={"wu_text": "谢谢侬"})
        elapsed = time.perf_counter() - started
        assert r.status_code in {503, 504}
        assert r.json()["error"]["code"].startswith("TTS_")
        assert elapsed < 10.0, f"TTS 连接超时没有收紧，耗时 {elapsed:.1f}s"


def test_live_mode_degrades_when_services_down(tmp_path):
    """live 模式下下游不可用时应返回结构化 error，而不是 500，也不阻塞已拿到的内容。"""
    s = Settings(
        mode="live", db_path=tmp_path / "live.db", runtime_dir=tmp_path / "runtime",
        asr_url="http://127.0.0.1:9", b_url="http://127.0.0.1:9", tts_url="http://127.0.0.1:9",
        asr_timeout=0.5, b_timeout=0.5, tts_timeout=0.5,
    )
    with TestClient(create_app(s)) as c:
        h = c.get("/api/health").json()
        assert h["mode"] == "live"
        assert all(not v["reachable"] for v in h["services"].values())

        r = c.post("/api/dialogue/turn", json={"speaker": "other", "text": "侬好"})
        assert r.status_code == 200
        d = r.json()
        assert d["understanding"] is None
        assert d["error"] and d["error"]["stage"] == "understanding"
        assert d["error"]["code"].startswith("UNDERSTAND_")
        assert d["turn_id"], "即使理解失败也应保留这一轮转写，便于历史回看"
        hist = c.get("/api/history", params={"session_id": d["session_id"]}).json()
        assert len(hist["turns"]) == 1 and hist["turns"][0]["error"]["stage"] == "understanding"

        t = c.post("/api/tts", json={"wu_text": "谢谢侬"})
        assert t.status_code in {503, 504}
        assert t.json()["tts_audio_url"] is None
        assert t.json()["error"]["code"].startswith("TTS_")
