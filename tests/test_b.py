import httpx
import pytest
from fastapi.testclient import TestClient

from app.backend.understanding_service import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("WUTALK_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with TestClient(app) as test_client:
        yield test_client


def test_menu_and_dictionary(client):
    r = client.post("/api/understand", json={"text": "今朝两份青椒肉丝一共24元。"}).json()
    u = r["understanding"]
    assert u["scene"] == "cafeteria_ordering"
    assert u["entities"] == dict(food=["青椒肉丝"], materials=["青椒", "肉"], quantity="两份", price="24元")
    entry = u["explanations"][0]
    assert entry["meaning"] == "今天" and entry["example"] and entry["evidence"] == ["lexicon:今朝"]


def test_context(client):
    response = client.post("/api/understand", json={
        "text": "那就再来两份。", "context": {"history": [{"text": "还有红烧肉伐？"}]}})
    u = response.json()["understanding"]
    assert u["entities"]["food"] == ["红烧肉"] and "context:history" in u["evidence"]
    response = client.post("/api/understand", json={
        "text": "搿个几钿？", "context": {"history": ["还有小笼和馄饨。"]}})
    assert response.json()["understanding"]["entities"]["food"] == []


def test_context_correction_resolves_candidate(client):
    # 候选纠错（同音 + 食堂词表）：gang 豆 -> 豇豆，低置信候选被直接转换
    text = "阿姨，今朝有 gang 豆炒肉伐？"
    r = client.post("/api/understand", json={"text": text}).json()
    u = r["understanding"]
    assert r["asr"]["corrected_text"].replace(" ", "") == "阿姨，今朝有豇豆炒肉伐？"
    corr = r["asr"]["corrections"]
    assert corr and corr[0]["to"] == "豇豆炒肉" and corr[0]["applied"] is True
    assert "豇豆炒肉" in u["entities"]["food"]
    assert u["needs_confirmation"] is False
    assert any(e["term"] == "豇豆" for e in u["explanations"])
    assert "今天有豇豆炒肉吗" in r["asr"]["mandarin"]


def test_unresolved_uncertain_span_still_confirms(client):
    # 没有候选可纠正时仍保留确认流程
    r = client.post("/api/understand", json={
        "text": "两份红烧肉", "low_conf_spans": [{"term": "两份", "confidence": 0.35}]}).json()
    u = r["understanding"]
    assert u["needs_confirmation"] is True and "确认" in u["suggested_response"]
    assert u["entities"]["quantity"] is None
    clar = u["clarifications"]
    assert clar and clar[0]["term"] == "两份"
    assert clar[0]["confidence"] == 0.35
    assert "两碗" in clar[0]["candidates"] or "二份" in clar[0]["candidates"]


def test_homophone_food_correction(client):
    r = client.post("/api/understand", json={"text": "阿姨，今朝还有缸头炒肉伐？"}).json()
    assert r["asr"]["corrected_text"] == "阿姨，今朝还有豇豆炒肉伐？"
    assert r["understanding"]["entities"]["food"] == ["豇豆炒肉"]
    assert r["understanding"]["scene"] == "cafeteria_ordering"
    corr = r["asr"]["corrections"]
    assert corr[0]["from"] == "缸头炒肉" and corr[0]["applied"] is True


def test_personal_hotword_correction(client):
    r = client.post("/api/understand", json={
        "text": "今朝有红烧内伐？",
        "hotwords": [{"from": "红烧内", "to": "红烧肉"}],
    }).json()
    assert r["asr"]["corrected_text"] == "今朝有红烧肉伐？"
    assert r["asr"]["corrections"][0]["reason"] == "personal_feedback"


def test_translation_contract_and_styles(client):
    a = client.post("/api/translate", json={"text": "侬啥辰光来？", "direction": "wu2cmn"}).json()
    assert a["asr"]["mandarin"] == "你什么时候来？"
    b = client.post("/api/translate?direction=cmn2wu", json={"text": "这个多少钱？", "style": "polite"}).json()
    assert b["generation"]["wu_text"] == "请问，搿个几钿？"
    d = client.post("/api/translate", json={"text": "这个多少钱？", "direction": "cmn2wu"}).json()
    assert d["generation"]["wu_text"] == "搿个几钿？"
    assert client.post("/api/translate", json={"text": "  "}).status_code == 422


def test_model_cannot_invent_order(client, monkeypatch):
    monkeypatch.setenv("WUTALK_LLM_BASE_URL", "http://localhost/v1")

    async def wrong(self, url, **kwargs):
        assert "不要" in kwargs["json"]["messages"][1]["content"]
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": '{"translation":"来三份面，加辣，20元。"}'}}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", wrong)
    r = client.post("/api/translate", json={"text": "来两份面，覅放辣椒。"}).json()
    assert r["translation"] == "来两份面，不要放辣椒。"


def test_invalid_model_result(client, monkeypatch):
    monkeypatch.setenv("WUTALK_LLM_BASE_URL", "http://localhost/v1")

    async def invalid(self, url, **kwargs):
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": "not JSON"}}]})

    monkeypatch.setattr(httpx.AsyncClient, "post", invalid)
    r = client.post("/api/understand", json={"text": "居委会啥辰光开门？"}).json()
    assert r["mode"] == "rules_fallback" and r["understanding"]["intent"] == "询问时间"


def test_shengjian_mutou_correction_and_reply(client):
    r = client.post("/api/understand", json={"text": "你们这里有没有生煎母头"}).json()
    a, u = r["asr"], r["understanding"]
    assert a["corrected_text"] == "你们这里有没有生煎馒头"
    assert a["mandarin"] == "你们这里有没有生煎馒头"
    corr = a["corrections"]
    assert corr[0]["from"] == "生煎母头" and corr[0]["to"] == "生煎馒头" and corr[0]["applied"]
    assert u["scene"] == "cafeteria_ordering" and "生煎馒头" in u["entities"]["food"]
    # 回应不能只是复述问句，且从“我”的角度说
    assert u["suggested_response"] != "你们这里有没有生煎馒头"
    assert "生煎馒头" in u["suggested_response"]


def test_scene_description_guides_understanding(client):
    r = client.post("/api/understand", json={
        "text": "今朝天气老好",
        "scene_description": "家庭交流：我在家里和上海长辈聊天。"}).json()
    u = r["understanding"]
    assert u["scene"] == "family"
    assert u["scene_description"] == "家庭交流：我在家里和上海长辈聊天。"
    assert u["suggested_response"]


def test_reply_role_perspective_declarative(client):
    # 对方告知“有生煎馒头”：我应做消费决定，而不是反问“有没有”
    r = client.post("/api/understand", json={"text": "今朝有生煎馒头"}).json()
    u = r["understanding"]
    assert "生煎馒头" in u["entities"]["food"]
    assert u["intent"] == "介绍菜品"
    assert "一份" in u["suggested_response"] or "来" in u["suggested_response"]
    assert not u["suggested_response"].rstrip("？?").endswith("吗")


def test_hospital_strict_scenario(client):
    r = client.post("/api/understand", json={"text": "帮我买点那个药，老早吃过的。"}).json()
    u = r["understanding"]
    assert u["scene"] == "hospital"
    assert u["needs_confirmation"] is True
    cl = u["clarification"]
    assert cl["state"] == "INCOMPLETE" and cl["strict"] is True
    assert any(i["type"] == "missing_field" and i["field"] == "medicine_name" for i in cl["issues"])
    assert any(a["type"] == "follow_up" and "药盒" in a.get("question", "") for a in cl["actions"])
    assert any("不能确定药物名称" in w for w in cl["warnings"])
    assert cl["safety_note"] and u["entities"]["medicine_name"] == []


def test_hospital_symptom_and_confirmed_states(client):
    r = client.post("/api/understand", json={"text": "我夜里厢胸口闷，气透勿过来。"}).json()
    u = r["understanding"]
    assert u["scene"] == "hospital" and "胸口闷" in u["entities"]["symptom"]
    assert u["clarification"]["state"] == "INCOMPLETE"
    assert any(i.get("field") == "duration" for i in u["clarification"]["issues"])
    # 明确用药信息 + 用户确认 → CONFIRMED
    r = client.post("/api/understand", json={"text": "我吃阿司匹林，一天三次，以前没过敏", "confirmed": True}).json()
    u = r["understanding"]
    assert u["entities"]["medicine_name"] == ["阿司匹林"]
    assert u["clarification"]["state"] == "CONFIRMED"
    # 普通食堂句保持 UNDERSTOOD
    r = client.post("/api/understand", json={"text": "今朝两份青椒肉丝一共24元。"}).json()
    assert r["understanding"]["clarification"]["state"] == "UNDERSTOOD"


def test_translate_strict_scenario_warning(client):
    r = client.post("/api/translate", json={"text": "帮我买点那个药，老早吃过的。", "direction": "cmn2wu"}).json()
    cl = r["clarification"]
    assert cl["state"] == "INCOMPLETE"
    assert any("不能确定药物名称" in w for w in cl["warnings"])


def test_config_driven_followups_and_output_cards(client):
    # 食堂 normal：点餐缺菜品 → 低严重度追问，不强制确认；输出点餐信息卡
    r = client.post("/api/understand", json={"text": "阿姨，来一份。"}).json()
    u = r["understanding"]
    assert u["scene"] == "cafeteria_ordering"
    cl = u["clarification"]
    assert cl["state"] == "INCOMPLETE" and cl["requires_confirmation"] is False
    assert any(i.get("field") == "food" and i.get("severity") == "low" for i in cl["issues"])
    assert any(a.get("type") == "follow_up" for a in cl["actions"])
    assert u["output_cards"] and u["output_cards"][0]["template"] == "order_summary"
    # 社区 normal：办证缺材料 → 低严重度追问
    r = client.post("/api/understand", json={"text": "办居住证"}).json()
    u = r["understanding"]
    assert u["scene"] == "community_service"
    assert any(i.get("field") == "materials" for i in u["clarification"]["issues"])
    # 已经在问材料时不重复追问
    r = client.post("/api/understand", json={"text": "办居住证要带哪些材料？"}).json()
    assert r["understanding"]["clarification"]["issues"] == []
    # 医院 strict：输出给医生看的信息卡（缺失项标待补充）
    r = client.post("/api/understand", json={"text": "帮我买点那个药，老早吃过的。"}).json()
    cards = r["understanding"]["output_cards"]
    assert cards and cards[0]["template"] == "medical_summary"
    items = {i["field"]: i for i in cards[0]["items"]}
    assert items["medicine_name"]["status"] == "缺少" and items["medicine_name"]["value"] == "待补充"
    assert items["duration"]["status"] == "待确认"


def test_dialect_terms_evidence_and_guess_downgrade(client):
    r = client.post("/api/understand", json={"text": "今朝有生煎馒头"}).json()
    terms = r["understanding"]["dialect_terms"]
    assert any(t["surface"] == "今朝" and t["canonical"] == "今朝"
               and t["meaning"] == "今天" and t["source"] == "lexicon" for t in terms)


def test_evidence_gate_conflict_literal_vs_phonetic():
    from app.backend.evidence_gate import validate_dialect_terms
    class T:
        def model_dump(self):
            return {"surface": "客乐", "canonical": "客乐", "meaning": "客人高兴",
                    "evidence": [], "confidence": "high"}
    corrections = [{"from": "客乐", "to": "老克勒", "applied": False,
                    "reason": "phonetic_lexicon", "evidence": ["phonetic:客乐≈老克勒"],
                    "confidence": "medium"}]
    terms, issues = validate_dialect_terms([T()], work="伊老客乐个", original="伊老客乐个",
                                           rule_terms=[], corrections=corrections)
    assert any(t["canonical"] == "老克勒" and t["source"] == "phonetic" for t in terms)
    assert any(i["type"] == "ambiguous_term" and i["term"] == "客乐" for i in issues)
    assert not any(t["meaning"] == "客人高兴" and t["confidence"] == "high" for t in terms)


def test_evidence_gate_unverified_llm_term_uses_speculation_threshold(monkeypatch):
    from app.backend.evidence_gate import validate_dialect_terms

    class T:
        def __init__(self, conf="medium"):
            self.conf = conf

        def model_dump(self):
            return {"surface": "早饭", "canonical": "早饭", "meaning": "早上吃的饭（推测）",
                    "evidence": ["llm:inference"], "confidence": self.conf}

    monkeypatch.delenv("WUTALK_LLM_SPECULATION_THRESHOLD", raising=False)
    terms, _ = validate_dialect_terms([T("medium")], work="侬早饭吃过了伐", original="侬早饭吃过了伐",
                                      rule_terms=[], corrections=[])
    guessed = next(t for t in terms if t["surface"] == "早饭")
    assert guessed["source"] == "llm_guess"
    assert guessed["confidence"] == "medium"  # 默认低阈值：保留 LLM 自评推测等级
    assert "llm:speculation_allowed" in guessed["evidence"]

    # 调高阈值后，低于阈值的推测会被压回 low（仍保留 llm_guess 标记）
    monkeypatch.setenv("WUTALK_LLM_SPECULATION_THRESHOLD", "0.70")
    terms, _ = validate_dialect_terms([T("medium")], work="侬早饭吃过了伐", original="侬早饭吃过了伐",
                                      rule_terms=[], corrections=[])
    guessed = next(t for t in terms if t["surface"] == "早饭")
    assert guessed["source"] == "llm_guess" and guessed["confidence"] == "low"
    assert "llm:below_speculation_threshold" in guessed["evidence"]
    # high（0.85）仍高于 0.70 阈值，可保留自评等级
    terms, _ = validate_dialect_terms([T("high")], work="侬早饭吃过了伐", original="侬早饭吃过了伐",
                                      rule_terms=[], corrections=[])
    guessed = next(t for t in terms if t["surface"] == "早饭")
    assert guessed["confidence"] == "high" and guessed["source"] == "llm_guess"


def test_merge_llm_speculative_correction_is_candidate_not_applied(monkeypatch):
    from app.backend.understanding_service import merge_llm_corrections

    class Corr:
        def __init__(self, frm, to, conf="medium"):
            self.from_ = frm
            self.to = to
            self.confidence = conf
            self.evidence = ["llm:inference"]

    class Model:
        def __init__(self, items):
            self.corrections = items

    monkeypatch.delenv("WUTALK_LLM_SPECULATION_THRESHOLD", raising=False)
    original = "阿拉今朝去白香相"
    corrected, corrs = merge_llm_corrections(
        original, {"corrections": []},
        Model([Corr("白香相", "白相相", "medium")]),
    )
    # 推测不静默改写原文，而是作为待确认候选进入 corrections
    assert corrected == original
    spec = next(c for c in corrs if c["reason"] == "llm_speculation")
    assert spec["from"] == "白香相" and spec["to"] == "白相相" and spec["applied"] is False
    assert "llm:inference" in spec["evidence"]

    # 阈值升高后，medium 推测被门槛拦截
    monkeypatch.setenv("WUTALK_LLM_SPECULATION_THRESHOLD", "0.80")
    corrected2, corrs2 = merge_llm_corrections(
        original, {"corrections": []},
        Model([Corr("白香相", "白相相", "medium")]),
    )
    assert corrected2 == original and not any(c.get("reason") == "llm_speculation" for c in corrs2)


def test_acoustic_candidates_endpoint_flow(client):
    # 嘉山河 is recalled via reading and auto-applied; an acoustic "against"
    # hint prevents the correction from being applied on that audio.
    r = client.post("/api/understand", json={"text": "阿拉坐下来嘉山河"}).json()
    assert r["asr"]["corrected_text"] == "阿拉坐下来嘎讪胡"

    r = client.post("/api/understand", json={
        "text": "阿拉坐下来嘉山河",
        "acoustic_candidates": [{
            "from": "嘉山河", "to": "嘎讪胡", "start": 5, "end": 8,
            "acoustic_delta": -0.36, "acoustic_support": "against",
        }],
    }).json()
    # Negative acoustic delta is metadata only; reading/lexicon correction wins.
    assert r["asr"]["corrected_text"] == "阿拉坐下来嘎讪胡"
    c = next(x for x in r["asr"]["corrections"] if x["from"] == "嘉山河")
    assert c["confidence"] == "high" and c["applied"] is True
    assert c["acoustic_support"] == "against"
    assert "asr:acoustic_against" not in c["evidence"]

    # Acoustic support upgrades a medium phonetic recall (客乐≈克勒).
    r = client.post("/api/understand", json={
        "text": "伊穿了客乐个",
        "acoustic_candidates": [{
            "from": "客乐", "to": "克勒", "start": 3, "end": 5,
            "acoustic_delta": 0.08, "acoustic_support": "support",
        }],
    }).json()
    assert r["asr"]["corrected_text"] == "伊穿了克勒个"


def test_lexicon_reload_endpoint(client):
    r = client.post("/api/lexicon/reload").json()
    assert r["ok"] is True and r["terms"] >= 100


def test_mandarin_override_replaces_translation(client):
    r = client.post("/api/understand", json={
        "text": "阿拉坐下来嘎讪胡",
        "mandarin_override": "【百炼AST译文】我们坐下来聊天。",
    }).json()
    assert r["asr"]["mandarin"] == "【百炼AST译文】我们坐下来聊天。"
    assert r["understanding"]["suggested_response"]


def test_merge_llm_context_correction_applies_canonical_homophone(monkeypatch):
    from app.backend.understanding_service import merge_llm_corrections

    class Corr:
        from_ = "侬好"
        to = "弄好"
        reason = "llm_context"
        confidence = "high"
        evidence = ["llm:context"]

    class Model:
        corrections = [Corr()]

    original = "做事体勿要淘浆糊，花头勿要太多，侬好侪坐下来嘎讪胡。"
    corrected, corrs = merge_llm_corrections(original, {"corrections": []}, Model())
    assert corrected == "做事体勿要淘浆糊，花头勿要太多，弄好侪坐下来嘎讪胡。"
    c = next(x for x in corrs if x["from"] == "侬好" and x["to"] == "弄好")
    assert c["reason"] == "llm_context" and c["applied"] is True
    assert "llm:context" in c["evidence"]


def test_context_correction_rejects_length_change():
    from app.backend.understanding_service import merge_llm_corrections

    class Corr:
        from_ = "侬好"
        to = "侬弄好"
        reason = "llm_context"
        confidence = "high"
        evidence = ["llm:context"]

    class Model:
        corrections = [Corr()]

    original = "做事体勿要淘浆糊，花头勿要太多，侬好侪坐下来嘎讪胡。"
    corrected, corrs = merge_llm_corrections(original, {"corrections": []}, Model())
    assert corrected == original
    assert not any(c.get("reason") == "llm_context" for c in corrs)


def test_low_conf_span_still_returns_llm_translation(client, monkeypatch):
    from app.backend import wu_llm
    from app.backend.understanding_service import wu_llm as svc_llm

    raw = "城隍庙有搿是梨膏糖老有名个带朋友去豫园白相侪买点五香豆老灵个"
    translated = "城隍庙的梨膏糖很有名，带朋友去豫园玩时都会买点五香豆。"

    async def fake_complete(prompt, schema, max_tokens=1024):
        if schema is wu_llm.Interpretation:
            return wu_llm.Interpretation(
                scene="general", intent="介绍梨膏糖", food=["梨膏糖", "五香豆"],
                materials=[], reply="下次去豫园我也买点尝尝。", mandarin=translated,
                corrected_text=raw, corrections=[], dialect_terms=[]), "llm"
        return wu_llm.Translation(
            translation=translated, corrected_text=raw,
            corrections=[], dialect_terms=[]), "llm"

    monkeypatch.setattr(svc_llm, "complete", fake_complete)
    r = client.post("/api/understand", json={
        "text": raw, "low_conf_spans": [{"term": "豆", "confidence": 0.3}]}).json()
    assert r["understanding"]["needs_confirmation"] is True
    assert r["asr"]["mandarin"] == translated
    assert r["asr"]["mandarin"] != r["asr"]["corrected_text"]

    t = client.post("/api/translate", json={
        "text": raw, "low_conf_spans": [{"term": "豆", "confidence": 0.3}]}).json()
    assert t["mode"] == "llm" and t["needs_confirmation"] is True
    assert t["translation"] == translated


def test_prompt_has_no_explicit_youhao_example():
    from app.backend.wu_llm import messages

    prompt = messages("今朝天气老好", [], "general", [], "understand", None,
                      {"intent": "陈述", "mandarin": "", "reply": "好的"})
    assert "弄好" not in prompt[0]["content"]
    assert "侬好" not in prompt[0]["content"]


def test_dialect_term_canonicalization_skips_common_mandarin_word():
    from app.backend.understanding_service import merge_llm_corrections

    class Term:
        def __init__(self, surface, canonical):
            self.surface = surface
            self.canonical = canonical
            self.evidence = ["llm:inference"]
            self.confidence = "high"

    class Model:
        corrections = []
        dialect_terms = [Term("花多", "花头"), Term("长度", "钟头")]

    corrected, corrs = merge_llm_corrections(
        "花多勿要太多亭子间长度还有", {"corrections": []}, Model())
    assert "花头" in corrected and "钟头" not in corrected
    assert any(c["from"] == "花多" and c["to"] == "花头" for c in corrs)


def test_rule_baseline_keeps_culture_nouns():
    from app.backend.wu_knowledge import translate_rules

    out = translate_rules("石库门搿个亭子间长度还有只老虎天窗夏天风吹进来老适意个", False, "casual")
    assert "石库门" in out and "亭子间" in out
    assert "上海传统里弄民居" not in out and "较小的房间" not in out
