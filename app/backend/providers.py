# -*- coding: utf-8 -*-
"""下游服务客户端（A: ASR 8001 / B: 理解与翻译 8003 / A: TTS 8002）与离线演示提供器。

- LiveProvider：真实 HTTP 调用，带超时与统一的错误对象；
- MockProvider：ASR 返回固定演示转写，TTS 返回 samples/tts_demo 里 A 预生成的沪语音频，
  理解与翻译则**在进程内**调用 B 的规则引擎（不联网、不需要模型文件）。
  一旦在 .env 里配置了 WUTALK_LLM_BASE_URL，B 的规则模块同样会尝试走 LLM，与真实服务一致。
"""
from __future__ import annotations

import asyncio
import re
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

ROOT = Path(__file__).resolve().parents[2]
TTS_DEMO_DIR = ROOT / "samples" / "tts_demo"

# 演示模式下，任何录音/上传都会依次得到这几条转写（循环使用）。
MOCK_TRANSCRIPTS: list[tuple[str, float]] = [
    ("阿姨，今朝还有豇豆炒肉伐？", 2.9),
    ("搿个几钿一份？", 2.1),
    ("请问有 gang 豆炒肉伐？", 3.2),
    ("今朝天气老好额。", 2.4),
]

MOCK_TTS_DURATIONS: dict[str, float] = {
    "food.wav": 3.84,
    "daily.wav": 5.36,
    "family.wav": 3.68,
    "community.wav": 5.56,
}

_LABEL = {
    "asr": "语音识别服务",
    "understanding": "理解服务",
    "generation": "翻译服务",
    "tts": "语音合成服务",
    "summary": "摘要服务",
}
_PREFIX = {"asr": "ASR", "understanding": "UNDERSTAND", "generation": "TRANSLATE", "tts": "TTS", "summary": "SUMMARY"}


class ProviderError(Exception):
    """下游模块失败时抛出，由 main.py 转成 response.error。"""

    def __init__(self, code: str, message: str, stage: str):
        super().__init__(message)
        self.code = code
        self.message = message
        self.stage = stage

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "stage": self.stage}


def _error_from_payload(data: Any, status_code: int, stage: str) -> ProviderError | None:
    """下游返回非 2xx 或带 error 字段时，转成 ProviderError。"""
    err = data.get("error") if isinstance(data, dict) else None
    if status_code < 400 and not err:
        return None
    prefix = _PREFIX[stage]
    label = _LABEL[stage]
    raw_code = str((err or {}).get("code") or f"HTTP_{status_code}")
    message = str((err or {}).get("message") or f"返回 HTTP {status_code}")
    code = raw_code if raw_code.startswith(prefix) else f"{prefix}_{raw_code}"
    return ProviderError(code, f"{label}：{message}", stage)


def _parse_json_response(response: httpx.Response, stage: str) -> dict:
    label = _LABEL[stage]
    prefix = _PREFIX[stage]
    try:
        data = response.json()
    except ValueError as exc:
        raise ProviderError(
            f"{prefix}_BAD_RESPONSE",
            f"{label}返回了无法解析的内容（HTTP {response.status_code}）。",
            stage,
        ) from exc
    err = _error_from_payload(data, response.status_code, stage)
    if err is not None:
        raise err
    if not isinstance(data, dict):
        raise ProviderError(f"{prefix}_BAD_RESPONSE", f"{label}返回了意料之外的数据结构。", stage)
    return data


class LiveProvider:
    """真实 HTTP 模式：app 8000 -> ASR 8001 / B 8003 / TTS 8002。"""

    mode = "live"

    def __init__(self, settings):
        self.asr_url = settings.asr_url.rstrip("/")
        self.b_url = settings.b_url.rstrip("/")
        self.tts_url = settings.tts_url.rstrip("/")
        self.asr_timeout = settings.asr_timeout
        self.b_timeout = settings.b_timeout
        self.tts_timeout = settings.tts_timeout

    async def _request_json(
        self, method: str, url: str, *, stage: str, timeout: float, **kwargs
    ) -> dict:
        label = _LABEL[stage]
        prefix = _PREFIX[stage]
        base = url.split("/api/", 1)[0]
        try:
            # 连接超时单独收紧：下游没启动时尽快失败，而不是让用户等满整个读超时（例如 TTS 65s）。
            http_timeout = httpx.Timeout(timeout, connect=min(3.0, float(timeout)))
            async with httpx.AsyncClient(trust_env=False, timeout=http_timeout) as client:
                response = await client.request(method, url, **kwargs)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                f"{prefix}_TIMEOUT",
                f"{label}响应超时（超过 {timeout:g} 秒）。",
                stage,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"{prefix}_UNAVAILABLE",
                f"无法连接{label}（{base}）。请确认服务已启动，或改用演示模式。",
                stage,
            ) from exc
        return _parse_json_response(response, stage)

    # ---------------------------------------------------------------- ASR
    async def asr(self, filename: str, data: bytes) -> dict:
        payload = await self._request_json(
            "POST",
            f"{self.asr_url}/api/asr",
            stage="asr",
            timeout=self.asr_timeout,
            files={"file": (filename or "audio.wav", data, "application/octet-stream")},
        )
        block = payload.get("asr")
        if not isinstance(block, dict) or "dialect_text" not in block:
            raise ProviderError("ASR_BAD_RESPONSE", "语音识别服务没有返回 asr 结果。", "asr")
        block.setdefault("normalized_text", block.get("dialect_text") or "")
        block.setdefault("mandarin", "")
        block.setdefault("language", None)
        block.setdefault("confidence", None)
        block.setdefault("low_conf_spans", [])
        return block

    # ------------------------------------------------- understanding / translate
    async def understand(self, text: str, history: list[str], low_conf_spans: list[dict],
                         hotwords: list[dict] | None = None,
                         scene_description: str | None = None,
                         confirmed: bool = False,
                         acoustic_candidates: list[dict] | None = None,
                         mandarin_override: str | None = None) -> dict:
        payload = {
            "text": text,
            "context": {"history": list(history)},
            "low_conf_spans": list(low_conf_spans or []),
            "hotwords": list(hotwords or []),
            "acoustic_candidates": list(acoustic_candidates or []),
            "scene_description": scene_description,
            "confirmed": bool(confirmed),
            "mandarin_override": mandarin_override,
        }
        data = await self._request_json(
            "POST", f"{self.b_url}/api/understand", stage="understanding",
            timeout=self.b_timeout, json=payload,
        )
        understanding = data.get("understanding")
        if not isinstance(understanding, dict):
            raise ProviderError("UNDERSTAND_BAD_RESPONSE", "理解服务没有返回 understanding 结果。", "understanding")
        asr_part = data.get("asr") or {}
        return {
            "understanding": understanding,
            "mandarin": asr_part.get("mandarin"),
            "corrected_text": asr_part.get("corrected_text"),
            "corrections": asr_part.get("corrections") or [],
            "original_text": asr_part.get("original_text"),
            "mode": data.get("mode") or "unknown",
        }

    async def translate(
        self, text: str, direction: str, style: str, history: list[str],
        low_conf_spans: list[dict] | None = None,
        hotwords: list[dict] | None = None,
        scene_description: str | None = None,
    ) -> dict:
        payload = {
            "text": text,
            "direction": direction,
            "style": style,
            "context": {"history": list(history)},
            "low_conf_spans": list(low_conf_spans or []),
            "hotwords": list(hotwords or []),
            "scene_description": scene_description,
        }
        return await self._request_json(
            "POST", f"{self.b_url}/api/translate", stage="generation",
            timeout=self.b_timeout, json=payload,
        )

    async def summarize(self, turns: list[dict]) -> dict:
        """UC-06：让 B 基于带 id 的对话轮次生成摘要/待办/材料清单。"""
        return await self._request_json(
            "POST", f"{self.b_url}/api/summarize", stage="summary",
            timeout=self.b_timeout, json={"turns": turns},
        )

    # ---------------------------------------------------------------- TTS
    async def tts(self, text: str, style: str | None = None) -> dict:
        data = await self._request_json(
            "POST", f"{self.tts_url}/api/tts", stage="tts",
            timeout=self.tts_timeout, json={"wu_text": text, "style": style or "casual"},
        )
        url = str(data.get("tts_audio_url") or "")
        if not url:
            raise ProviderError("TTS_BAD_RESPONSE", "语音合成服务没有返回音频地址。", "tts")
        name = url.split("?", 1)[0].rstrip("/").split("/")[-1]
        if not name:
            raise ProviderError("TTS_BAD_RESPONSE", "语音合成服务返回的音频地址为空。", "tts")
        return {
            "tts_audio_url": f"/api/tts/files/{name}",
            "timing_ms": data.get("timing_ms"),
            "duration_s": data.get("duration_s"),
        }

    async def tts_file(self, name: str) -> tuple[bytes, str]:
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(30.0, connect=3.0)) as client:
                response = await client.get(f"{self.tts_url}/api/tts/files/{quote(name)}")
        except httpx.HTTPError as exc:
            raise ProviderError(
                "TTS_UNAVAILABLE", f"无法连接语音合成服务（{self.tts_url}）。", "tts"
            ) from exc
        if response.status_code == 404:
            raise FileNotFoundError(name)
        if response.status_code >= 400:
            raise ProviderError("TTS_HTTP_ERROR", "无法从语音合成服务获取音频文件。", "tts")
        return response.content, response.headers.get("content-type") or "audio/wav"

    # ------------------------------------------------------------- health
    @staticmethod
    async def _probe(base_url: str, keys: tuple[str, ...]) -> dict:
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(1.5, connect=0.8)) as client:
                response = await client.get(base_url.rstrip("/") + "/health")
            try:
                data = response.json()
            except ValueError:
                data = {}
            if not isinstance(data, dict):
                data = {}
            return {
                "reachable": response.status_code == 200,
                "status": data.get("status") or ("ok" if response.status_code == 200 else f"http_{response.status_code}"),
                "detail": {k: data.get(k) for k in keys if k in data},
            }
        except Exception as exc:  # noqa: BLE001 - health 只报告，不抛错
            return {"reachable": False, "status": "unreachable", "detail": {"error": type(exc).__name__}}

    async def health(self) -> dict:
        asr, understanding, tts = await asyncio.gather(
            self._probe(self.asr_url, ("status", "model_exists", "loaded")),
            self._probe(self.b_url, ("status", "llm_configured", "terms")),
            self._probe(self.tts_url, ("status", "model_dir_exists", "loaded", "load_error")),
        )
        return {"asr": asr, "understanding": understanding, "tts": tts}

    async def aclose(self) -> None:
        return None


class MockProvider:
    """离线演示模式：模拟 ASR / TTS，理解与翻译走 B 的进程内规则引擎。"""

    mode = "mock"

    def __init__(self, settings):
        self._counter = 0
        self._b_client: httpx.AsyncClient | None = None
        self._lock = threading.Lock()

    # -- B 规则模块（进程内 ASGI，不走网络） --------------------------------
    def _b(self) -> httpx.AsyncClient:
        if self._b_client is None:
            from .understanding_service import app as b_app

            self._b_client = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=b_app),
                base_url="http://wutalk-b-internal",
            )
        return self._b_client

    async def _call_b(self, path: str, payload: dict, stage: str) -> dict:
        try:
            response = await self._b().post(path, json=payload, timeout=30)
        except ProviderError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ProviderError(
                f"{_PREFIX[stage]}_FAILED",
                f"规则理解模块调用失败：{type(exc).__name__}: {exc}",
                stage,
            ) from exc
        return _parse_json_response(response, stage)

    # ---------------------------------------------------------------- ASR
    async def asr(self, filename: str, data: bytes) -> dict:
        with self._lock:
            index = self._counter
            self._counter += 1
        text, duration = MOCK_TRANSCRIPTS[index % len(MOCK_TRANSCRIPTS)]
        return {
            "dialect_text": text,
            "normalized_text": text,
            "mandarin": "",
            "language": "shanghainese",
            "confidence": None,
            "low_conf_spans": [],
            "duration_s": duration,
            "timing_ms": 118.0,
            "rtf": 0.04,
            "tokens": list(text),
            "filename": filename,
            "mock": True,
        }

    async def understand(self, text: str, history: list[str], low_conf_spans: list[dict],
                         hotwords: list[dict] | None = None,
                         scene_description: str | None = None,
                         confirmed: bool = False,
                         acoustic_candidates: list[dict] | None = None,
                         mandarin_override: str | None = None) -> dict:
        payload = {
            "text": text,
            "context": {"history": list(history)},
            "low_conf_spans": list(low_conf_spans or []),
            "hotwords": list(hotwords or []),
            "acoustic_candidates": list(acoustic_candidates or []),
            "scene_description": scene_description,
            "confirmed": bool(confirmed),
            "mandarin_override": mandarin_override,
        }
        data = await self._call_b("/api/understand", payload, "understanding")
        understanding = data.get("understanding")
        if not isinstance(understanding, dict):
            raise ProviderError("UNDERSTAND_BAD_RESPONSE", "规则理解模块没有返回 understanding 结果。", "understanding")
        asr_part = data.get("asr") or {}
        return {
            "understanding": understanding,
            "mandarin": asr_part.get("mandarin"),
            "corrected_text": asr_part.get("corrected_text"),
            "corrections": asr_part.get("corrections") or [],
            "original_text": asr_part.get("original_text"),
            "mode": data.get("mode") or "rules",
        }

    async def translate(
        self, text: str, direction: str, style: str, history: list[str],
        low_conf_spans: list[dict] | None = None,
        hotwords: list[dict] | None = None,
        scene_description: str | None = None,
    ) -> dict:
        payload = {
            "text": text,
            "direction": direction,
            "style": style,
            "context": {"history": list(history)},
            "low_conf_spans": list(low_conf_spans or []),
            "hotwords": list(hotwords or []),
            "scene_description": scene_description,
        }
        return await self._call_b("/api/translate", payload, "generation")

    async def summarize(self, turns: list[dict]) -> dict:
        return await self._call_b("/api/summarize", {"turns": turns}, "summary")

    # ---------------------------------------------------------------- TTS
    @staticmethod
    def _pick_demo_name(text: str) -> str:
        if re.search(r"社区|居委|街道|物业|证件|身份证|登记|材料|报修|窗口|办理|居住证|社保", text):
            return "community.wav"
        if re.search(r"姆妈|阿爸|阿妈|外婆|爷爷|奶奶|屋里|回家|困觉|小囡|囡囡|妈妈|爸爸|家里|睡觉", text):
            return "family.wav"
        if re.search(r"食堂|菜|饭|面|吃|几钿|多少钱|小笼|生煎|豇豆|阿姨|肉|汤|早点|包子|馄饨", text):
            return "food.wav"
        return "daily.wav"

    async def tts(self, text: str, style: str | None = None) -> dict:
        name = self._pick_demo_name(text)
        return {
            "tts_audio_url": f"/api/tts/files/{name}",
            "timing_ms": 210.0,
            "duration_s": MOCK_TTS_DURATIONS.get(name),
            "mock": True,
            "note": "演示模式播放的是预生成样例音频，并非当前文本的实时合成。",
        }

    async def tts_file(self, name: str) -> tuple[bytes, str]:
        if name not in MOCK_TTS_DURATIONS:
            raise FileNotFoundError(name)
        path = TTS_DEMO_DIR / name
        if not path.is_file():
            raise FileNotFoundError(name)
        return path.read_bytes(), "audio/wav"

    # ------------------------------------------------------------- health
    async def health(self) -> dict:
        return {
            "asr": {"reachable": True, "status": "mock", "detail": {"mode": "固定演示转写（循环 4 条样例）"}},
            "understanding": {"reachable": True, "status": "rules-in-process", "detail": {"mode": "进程内调用 B 的规则引擎"}},
            "tts": {"reachable": True, "status": "mock", "detail": {"mode": "预生成沪语演示音频"}},
        }

    async def aclose(self) -> None:
        if self._b_client is not None:
            await self._b_client.aclose()
            self._b_client = None


def build_provider(settings):
    if settings.mode == "live":
        return LiveProvider(settings)
    return MockProvider(settings)
