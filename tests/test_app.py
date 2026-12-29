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
def client(settings, monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("WUTALK_LLM_BASE_URL", raising=False)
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


def test_candidate_term_auto_corrected(client):
    r = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "请问有 gang 豆炒肉伐？"})
    d = r.json()
    assert d["error"] is None
    u = d["understanding"]
    # 候选纠错：gang 豆 -> 豇豆，纠正结果作为本轮正式文本
    assert "豇豆" in d["text"]
    assert d["asr"]["dialect_text"] == "请问有 gang 豆炒肉伐？"
    assert d["asr"]["corrected_text"].replace(" ", "") == "请问有豇豆炒肉伐？"
    corr = d["asr"]["corrections"]
    assert corr and corr[0]["applied"] is True and corr[0]["to"] == "豇豆炒肉"
    assert u["needs_confirmation"] is False
    assert "豇豆炒肉" in u["entities"]["food"]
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


def test_session_search_export_and_summary(client):
    a = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "阿姨，今朝还有豇豆炒肉伐？"}).json()
    sid_a = a["session_id"]
    a2 = client.post("/api/dialogue/turn", json={
        "speaker": "me", "text": "这个小笼多少钱一份？", "style": "polite", "session_id": sid_a,
    }).json()
    b = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "办居住证要带啥材料？"}).json()
    sid_b = b["session_id"]

    # 搜索：标题、任意轮次正文都能命中；% / _ 按字面匹配，不是通配符
    hit = client.get("/api/history", params={"q": "小笼"}).json()
    assert [s["id"] for s in hit["sessions"]] == [sid_a]
    hit2 = client.get("/api/history", params={"q": "居住证"}).json()
    assert [s["id"] for s in hit2["sessions"]] == [sid_b]
    assert client.get("/api/history", params={"q": "不存在的词zzz"}).json()["sessions"] == []
    assert client.get("/api/history", params={"q": "%"}).json()["sessions"] == []
    assert len(client.get("/api/history").json()["sessions"]) == 2

    # 导出 Markdown
    md = client.get(f"/api/history/{sid_a}/export", params={"format": "md"})
    assert md.status_code == 200
    assert md.headers["content-type"].startswith("text/markdown")
    assert "attachment" in md.headers["content-disposition"] and md.headers["content-disposition"].endswith('.md"')
    body = md.text
    assert "# WuTalk 对话记录" in body
    assert "阿姨，今朝还有豇豆炒肉伐？" in body
    assert "这个小笼多少钱一份？" in body
    assert "请问，搿个小笼几钿一份？" in body
    assert "沪语表达" in body and "建议回应" not in body

    # 导出 JSON
    ej = client.get(f"/api/history/{sid_a}/export", params={"format": "json"})
    assert ej.status_code == 200
    assert "attachment" in ej.headers["content-disposition"] and ".json" in ej.headers["content-disposition"]
    exported = ej.json()
    assert exported["session"]["id"] == sid_a and len(exported["turns"]) == 2
    assert exported["turns"][1]["id"] == a2["turn_id"] and exported["exported_at"]

    assert client.get(f"/api/history/{sid_a}/export", params={"format": "pdf"}).status_code == 422
    assert client.get("/api/history/s_nope/export").status_code == 404

    # UC-06 小结（测试环境未配 LLM → 规则兜底：轮次统计，摘要项为空列表）
    sm = client.post("/api/summary", json={"session_id": sid_a})
    assert sm.status_code == 200
    sd = sm.json()
    assert sd["error"] is None and sd["turns_used"] == 2
    assert sd["mode"] in {"rules", "rules_fallback", "llm"}
    assert "共 2 轮" in sd["summary"]["summary"]
    assert isinstance(sd["summary"]["todos"], list)
    assert isinstance(sd["summary"]["facts"], list)
    assert isinstance(sd["summary"]["materials"], list)
    assert client.post("/api/summary", json={}).status_code == 422
    assert client.post("/api/summary", json={"session_id": "s_nope"}).status_code == 404


def test_tts_cache_dedupe(client, tmp_path):
    text = "阿姨，今朝还有豇豆炒肉伐？"
    first = client.post("/api/tts", json={"wu_text": text}).json()
    second = client.post("/api/tts", json={"wu_text": text}).json()
    assert first["cached"] is False and second["cached"] is True
    assert first["tts_audio_url"] == second["tts_audio_url"]
    assert first["duration_s"] == second["duration_s"]
    # 不同语气是不同缓存键；不同文本也会真正合成
    other_style = client.post("/api/tts", json={"wu_text": text, "style": "polite"}).json()
    assert other_style["cached"] is False
    other_text = client.post("/api/tts", json={"wu_text": "谢谢侬"}).json()
    assert other_text["cached"] is False and other_text["tts_audio_url"] != first["tts_audio_url"]

    # 缓存持久化：同一 SQLite 上重启 app 仍能命中
    from app.backend.main import create_app
    from fastapi.testclient import TestClient
    settings = Settings(mode="mock", db_path=tmp_path / "test.db", runtime_dir=tmp_path / "runtime")
    with TestClient(create_app(settings)) as c2:
        again = c2.post("/api/tts", json={"wu_text": text}).json()
        assert again["cached"] is True and again["tts_audio_url"] == first["tts_audio_url"]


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
    assert set(sc) == {"cafeteria_ordering", "community_service", "family", "general", "hospital"}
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


def test_scene_description_session(client):
    r = client.post("/api/dialogue/turn", json={
        "speaker": "other", "text": "今朝天气老好",
        "scene_description": "家庭交流：我在家里和上海长辈聊天。"})
    d = r.json()
    assert r.status_code == 200 and d["error"] is None
    assert d["scene_description"] == "家庭交流：我在家里和上海长辈聊天。"
    assert d["understanding"]["scene"] == "family"
    sid = d["session_id"]
    hist = client.get("/api/history", params={"session_id": sid}).json()
    assert hist["session"]["scene_description"] == "家庭交流：我在家里和上海长辈聊天。"
    # 更新/清除场景描述
    r = client.post(f"/api/history/{sid}/scene", json={"scene_description": "社区服务：在社区办事"})
    assert r.status_code == 200 and r.json()["session"]["scene_description"] == "社区服务：在社区办事"
    r = client.post(f"/api/history/{sid}/scene", json={"scene_description": ""})
    assert r.json()["session"]["scene_description"] is None
    # 超长被拒绝
    r = client.post(f"/api/history/{sid}/scene", json={"scene_description": "x" * 201})
    assert r.status_code == 422


def test_confirm_turn_and_personal_terms(client):
    # 1) 对方轮：先存一轮带有不确定写的文本
    r = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "两份红烧肉"})
    d = r.json()
    tid = d["turn_id"]
    assert d["understanding"]["entities"]["quantity"] == "两份"
    # 2) 确认/改为“两碗红烧肉”：重算当前轮并写入个人纠错词
    r = client.post(f"/api/turns/{tid}/confirm", json={"corrected_text": "两碗红烧肉"})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["turn"]["text"] == "两碗红烧肉"
    assert data["turn"]["understanding"]["entities"]["quantity"] == "两碗"
    assert data["turn"]["asr"]["confirmed"] is True
    assert data["turn"]["asr"]["low_conf_spans"] == []
    # 3) 个人纠错词接口
    terms = client.get("/api/personal-terms").json()["terms"]
    assert any(t["from"] == "两份" and t["to"] == "两碗" for t in terms)
    r = client.post("/api/personal-terms", json={"from": "缸头", "to": "豇豆"})
    assert r.status_code == 200 and r.json()["ok"] is True
    terms = client.get("/api/personal-terms").json()["terms"]
    manual = next(t for t in terms if t["from"] == "缸头")
    assert manual["source"] == "manual"
    assert client.delete(f"/api/personal-terms/{manual['id']}").status_code == 200
    # 4) 后续轮命中个人纠错词：原写“两份红烧肉”自动变成“两碗红烧肉”
    r = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "两份红烧肉"})
    d2 = r.json()
    assert d2["text"] == "两碗红烧肉"
    assert any(c["reason"] == "personal_feedback" for c in (d2["asr"].get("corrections") or []))
    # 5) 参数校验
    assert client.post(f"/api/turns/{tid}/confirm", json={"corrected_text": ""}).status_code == 422
    assert client.post("/api/turns/not_exist/confirm", json={"corrected_text": "x"}).status_code == 404
    assert client.post("/api/personal-terms", json={"from": "a", "to": "a"}).status_code == 422


def test_hospital_scenario_clarification_and_confirm(client):
    # 医院场景 strict：药名不明确 → INCOMPLETE + 追问 + 风险提示，不擅自补全
    r = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "帮我买点那个药，老早吃过的。"})
    d = r.json()
    assert d["error"] is None
    u = d["understanding"]
    assert u["scene"] == "hospital"
    assert u["needs_confirmation"] is True
    cl = u["clarification"]
    assert cl["state"] == "INCOMPLETE" and cl["strict"] is True
    fields = [i.get("field") for i in cl["issues"]]
    assert "medicine_name" in fields
    assert any(a["type"] == "follow_up" and a.get("question") for a in cl["actions"])
    assert any("不能确定药物名称" in w for w in cl["warnings"])
    assert cl["safety_note"]
    assert u["entities"].get("medicine_name") == []
    # 确认/补充药名后重算：药名明确、无缺失（无过敏/剂量触发词时不再追问）
    r = client.post(f"/api/turns/{d['turn_id']}/confirm", json={"corrected_text": "帮我买点阿司匹林，老早吃过的。"})
    data = r.json()
    assert data["ok"] is True
    u2 = data["turn"]["understanding"]
    assert u2["entities"]["medicine_name"] == ["阿司匹林"]
    assert u2["clarification"]["state"] == "CONFIRMED"
    assert u2["clarification"]["confirmed"] is True
    assert u2["needs_confirmation"] is False


def test_hospital_symptom_followup_and_translation_warning(client):
    r = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "我夜里厢胸口闷，气透勿过来。"})
    u = r.json()["understanding"]
    assert u["scene"] == "hospital"
    assert "胸口闷" in u["entities"]["symptom"]
    assert u["clarification"]["state"] == "INCOMPLETE"
    assert any(i.get("field") == "duration" for i in u["clarification"]["issues"])
    # 我说普通话：严格场景给出警告与澄清（不再静默生成确定订单式表达）
    r2 = client.post("/api/dialogue/turn", json={"speaker": "me", "text": "帮我买点那个药，老早吃过的。"})
    d2 = r2.json()
    assert d2["error"] is None
    gcl = d2["generation"]["clarification"]
    assert gcl["state"] == "INCOMPLETE" and any("不能确定药物名称" in w for w in gcl["warnings"])


def test_session_communication_state_and_field_answers(client):
    # 1) 医院缺药名 → 会话状态出现 pending 药名与已提取事实
    r = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "帮我买点那个药，老早吃过的。"})
    d = r.json()
    cs = d["communication_state"]
    assert cs["scene"] == "hospital" and cs["status"] == "waiting_confirmation"
    assert any(p["field"] == "medicine_name" for p in cs["pending"])
    assert cs["confirmed_facts"]["duration"]["value"] == "老早"
    sid = d["session_id"]
    hist = client.get("/api/history", params={"session_id": sid}).json()
    assert hist["session"]["communication_state"]["status"] == "waiting_confirmation"
    st = client.get(f"/api/history/{sid}/state").json()
    assert st["session_id"] == sid and st["communication_state"]["scene"] == "hospital"
    # 2) 我发出追问 → pending.asked_turn_id 被关联
    q = "您说的是之前常吃的那种药吗？药盒上写的名字是什么？有没有药盒或者照片？"
    me = client.post("/api/dialogue/turn", json={"speaker": "me", "text": q, "session_id": sid}).json()
    med_pending = next(p for p in me["communication_state"]["pending"] if p["field"] == "medicine_name")
    assert med_pending.get("asked_turn_id") == me["turn_id"]
    # 3) 确认接口直接回填药名 → pending 清除、事实补齐
    conf = client.post(f"/api/turns/{d['turn_id']}/confirm", json={
        "corrected_text": "帮我买点阿司匹林，老早吃过的。",
        "field_answers": {"medicine_name": "阿司匹林"},
    }).json()
    cs2 = conf["communication_state"]
    assert cs2["confirmed_facts"]["medicine_name"]["value"] == ["阿司匹林"]
    assert not any(p["field"] == "medicine_name" for p in cs2["pending"])
    assert cs2["status"] == "ready"


def test_strict_translation_reference_only(client):
    r = client.post("/api/dialogue/turn", json={"speaker": "me", "text": "帮我买点那个药，老早吃过的。"})
    d = r.json()
    gen = d["generation"]
    assert d["error"] is None
    assert gen["reference_only"] is True
    assert gen["clarification"]["state"] == "INCOMPLETE"
    # 普通食堂句不触发参考态
    r2 = client.post("/api/dialogue/turn", json={"speaker": "me", "text": "这个小笼多少钱一份？"})
    assert r2.json()["generation"]["reference_only"] is False
    # 追问句（本身在向对方确认药名）不应被 gate，允许合成沪语去问
    r3 = client.post("/api/dialogue/turn", json={
        "speaker": "me",
        "text": "您说的是之前常吃的那种药吗？药盒上写的名字是什么？有没有药盒或者照片？",
    })
    g3 = r3.json()["generation"]
    assert g3["reference_only"] is False
    assert g3["clarification"]["state"] != "INCOMPLETE"


def test_lexicon_crud_persists_and_refreshes_reading_dict(tmp_path, monkeypatch):
    """读音词典前端可增删改：落盘 CSV、刷新 B/读音缓存、非法输入被拒绝。"""
    import csv
    import shutil
    from app.backend import phonetic, wu_knowledge
    from app.backend.main import Settings, create_app

    real_lex = ROOT / "data" / "lexicon" / "shanghai.csv"
    tmp_lex = tmp_path / "shanghai.csv"
    shutil.copy(real_lex, tmp_lex)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("WUTALK_LLM_BASE_URL", raising=False)
    old_wu_path, old_ph_path = wu_knowledge.LEXICON_PATH, phonetic.LEXICON_PATH
    monkeypatch.setattr(wu_knowledge, "LEXICON_PATH", tmp_lex)
    monkeypatch.setattr(phonetic, "LEXICON_PATH", tmp_lex)
    settings = Settings(mode="mock", db_path=tmp_path / "crud.db",
                        runtime_dir=tmp_path / "runtime", lexicon_path=tmp_lex)
    try:
        with TestClient(create_app(settings)) as c:
            before = c.get("/api/lexicon").json()["total"]
            payload = {
                "term": "白相相", "meaning": "玩玩看", "reading": "bah sian sian",
                "reading_source": "manual", "reading_confidence": "high",
                "scene": "日常", "example": "阿拉白相相伐？", "confusable": "",
            }
            r = c.post("/api/lexicon", json=payload)
            assert r.status_code == 201, r.text
            created = r.json()["entry"]
            assert created["term"] == "白相相" and created["reading"] == "bah sian sian"
            assert created["reading_source"] == "manual" and created["reading_confidence"] == "high"
            assert r.json()["b_reloaded"] is True
            assert r.json()["total"] == before + 1

            # 已写入 CSV，并出现在读音词典搜索里（可按读音/来源搜索）
            rows = {row["term"]: row for row in csv.DictReader(tmp_lex.open(encoding="utf-8-sig"))}
            assert rows["白相相"]["reading"] == "bah sian sian"
            hit = c.get("/api/lexicon", params={"q": "bah sian sian", "limit": 500}).json()
            assert hit["total"] == 1 and hit["entries"][0]["term"] == "白相相"

            # B 的规则解释在刷新后立即认得新增词条
            turn = c.post("/api/dialogue/turn", json={"speaker": "other", "text": "阿拉白相相伐？"}).json()
            assert any(e.get("term") == "白相相" and e.get("meaning") == "玩玩看"
                       for e in turn["understanding"].get("explanations", []))

            # 重复词条与缺字段
            assert c.post("/api/lexicon", json=payload).status_code == 409
            bad = c.post("/api/lexicon", json={"term": "缺读音", "meaning": "x"})
            assert bad.status_code == 422 and bad.json()["error"]["code"] == "BAD_LEXICON_ENTRY"

            # 编辑：可改释义/读音/来源/置信度，但不能改名
            upd = c.put("/api/lexicon/" + quote("白相相"), json={
                "meaning": "玩玩、逛逛", "reading": "bah sian sian",
                "reading_source": "manual", "reading_confidence": "medium",
                "scene": "日常",
            })
            assert upd.status_code == 200, upd.text
            assert upd.json()["entry"]["meaning"] == "玩玩、逛逛"
            assert upd.json()["entry"]["reading_confidence"] == "medium"
            assert upd.json()["b_reloaded"] is True
            rows = {row["term"]: row for row in csv.DictReader(tmp_lex.open(encoding="utf-8-sig"))}
            assert rows["白相相"]["meaning"] == "玩玩、逛逛"
            rename = c.put("/api/lexicon/" + quote("白相相"), json={
                "term": "新名字", "meaning": "x", "reading": "x",
            })
            assert rename.status_code == 422

            # 删除
            dec = c.delete("/api/lexicon/" + quote("白相相"))
            assert dec.status_code == 200 and dec.json()["b_reloaded"] is True
            assert c.get("/api/lexicon/" + quote("白相相")).status_code == 404
            assert len(list(csv.DictReader(tmp_lex.open(encoding="utf-8-sig")))) == before
            assert c.delete("/api/lexicon/" + quote("白相相")).status_code == 404
    finally:
        wu_knowledge.LEXICON_PATH = old_wu_path
        phonetic.LEXICON_PATH = old_ph_path
        wu_knowledge.reload_lexicon()
        phonetic.clear_lexicon_caches()


def test_dialogue_turn_bailian_ast_engine_switch(client, monkeypatch):
    """切换百炼 AST：跳过本地 ASR，使用 AST 转写/译文，并仍由 B 生成场景与建议回复。"""
    from app.backend import bailian_ast

    async def fake_translate(audio_bytes, filename="audio.wav", mime=None):
        assert audio_bytes  # 收到了上传的音频
        return {
            "transcript": "阿拉坐下来嘎讪胡",
            "translation": "我们坐下来聊天。",
            "model": "qwen3-omni-flash",
            "timing_ms": 123.4,
            "usage": {},
        }

    monkeypatch.setattr(bailian_ast, "translate_audio", fake_translate)
    with SAMPLE_WAV.open("rb") as f:
        r = client.post(
            "/api/dialogue/turn",
            data={"speaker": "other", "engine": "bailian_ast"},
            files={"file": ("sample.wav", f.read(), "audio/wav")},
        )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["error"] is None
    assert d["engine"] == "bailian_ast"
    assert d["asr"]["source"] == "bailian_ast"
    assert d["asr"]["ast_model"] == "qwen3-omni-flash"
    assert d["asr"]["ast_transcript"] == "阿拉坐下来嘎讪胡"
    assert d["asr"]["mandarin"] == "我们坐下来聊天。"
    assert d["asr"]["corrected_text"] == "阿拉坐下来嘎讪胡"
    # 纯 AST 对照模式：不调用 B/LLM，不产生 understanding/建议回复/词条
    assert d["understanding"] is None
    assert d["mode"] == "bailian_ast"

    # 非法 engine 被拒绝
    bad = client.post("/api/dialogue/turn", json={
        "speaker": "other", "text": "侬好", "engine": "unknown-engine",
    })
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "BAD_ENGINE"

    # 文字输入即使选了百炼 AST，也走本地链路（AST 只作用于对方音频）
    local = client.post("/api/dialogue/turn", json={
        "speaker": "other", "text": "今朝天气老好额", "engine": "bailian_ast",
    }).json()
    assert local["error"] is None and local["engine"] == "local"


def test_dialogue_turn_bailian_ast_error_is_reported(client, monkeypatch):
    from app.backend import bailian_ast

    async def fail_translate(audio_bytes, filename="audio.wav", mime=None):
        raise bailian_ast.BailianAstError("AST_TIMEOUT", "百炼 AST 响应超时，请重试。")

    monkeypatch.setattr(bailian_ast, "translate_audio", fail_translate)
    with SAMPLE_WAV.open("rb") as f:
        r = client.post(
            "/api/dialogue/turn",
            data={"speaker": "other", "engine": "bailian_ast"},
            files={"file": ("sample.wav", f.read(), "audio/wav")},
        )
    assert r.status_code == 200
    d = r.json()
    assert d["error"]["code"] == "AST_TIMEOUT"
    assert d["error"]["stage"] == "ast"


def test_bailian_ast_parse_json_content():
    from app.backend.bailian_ast import _parse_json_content
    t, m = _parse_json_content('{"transcript":"侬好","translation":"你好"}')
    assert t == "侬好" and m == "你好"
    t, m = _parse_json_content('```json\n{"transcript": "侬好", "translation": "你好"}\n```')
    assert t == "侬好" and m == "你好"
    t, m = _parse_json_content('纯文本译文')
    assert t == "" and m == "纯文本译文"
    assert _parse_json_content("") == ("", "")


def test_undo_last_turn(client):
    first = client.post("/api/dialogue/turn", json={"speaker": "other", "text": "今朝天气老好额。"}).json()
    sid = first["session_id"]
    second = client.post("/api/dialogue/turn", json={
        "speaker": "other", "text": "阿婆，今朝有生煎馒头伐？", "session_id": sid,
    }).json()
    assert second["turn_id"]

    r = client.post(f"/api/history/{sid}/undo")
    assert r.status_code == 200
    d = r.json()
    assert d["ok"] is True and d["removed_turn_id"] == second["turn_id"]
    assert d["turns_remaining"] == 1
    hist = client.get("/api/history", params={"session_id": sid}).json()
    assert len(hist["turns"]) == 1 and hist["turns"][0]["id"] == first["turn_id"]

    r2 = client.post(f"/api/history/{sid}/undo")
    assert r2.status_code == 200 and r2.json()["turns_remaining"] == 0
    hist2 = client.get("/api/history", params={"session_id": sid}).json()
    assert hist2["turns"] == [] and hist2["session"]["title"] == "新对话"
    r3 = client.post(f"/api/history/{sid}/undo")
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "NOTHING_TO_UNDO"
    assert client.post("/api/history/s_missing/undo").status_code == 404
