import httpx
import pytest
from fastapi.testclient import TestClient

from app.backend.understanding_service import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("WUTALK_LLM_BASE_URL", raising=False)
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


def test_uncertain_tokens(client):
    text = "阿姨，今朝有 gang 豆炒肉伐？"
    r = client.post("/api/understand", json={"text": text}).json()
    u = r["understanding"]
    card = next(x for x in u["explanations"] if x["term"] == "gang 豆")
    assert card["confidence"] == "low" and "可能" in card["meaning"]
    assert u["needs_confirmation"] and "请确认" in u["suggested_response"]
    assert not u["entities"]["food"] and r["asr"]["mandarin"] == text
    r = client.post("/api/understand", json={
        "text": "两份红烧肉", "low_conf_spans": [{"term": "两份", "confidence": 0.35}]}).json()
    assert r["understanding"]["entities"]["quantity"] is None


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
