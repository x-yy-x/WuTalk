# -*- coding: utf-8 -*-
"""Optional Bailian (DashScope) AST client: audio -> (Wu transcript, Mandarin translation).

Uses the OpenAI-compatible DashScope endpoint with a multimodal audio model
(default ``qwen3-omni-flash``).  This is an experimental alternative to the
local ASR + correction + LLM pipeline; it is only called when the user selects
the Bailian AST engine from the frontend.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
try:  # 本地开发时允许从仓库根目录 .env 读取 key
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception:  # noqa: BLE001
    pass

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_MODEL = "qwen3-omni-flash"
DEFAULT_TIMEOUT = 60.0
MAX_AUDIO_SECONDS = 60.0
# DashScope base64 audio input limit is 10 MB; leave room for JSON overhead.
MAX_WAV_BYTES = 8_500_000

AST_PROMPT = (
    "请仔细聆听这段上海话语音，返回一个JSON对象，包含两个字段："
    "transcript 是沪语原文转写（尽量保留方言字，按语义自然断句并加标点），"
    "translation 是通顺自然的普通话翻译。"
    "翻译要像母语者会说的完整普通话：按语义和语气自然分句、补足必要的主语和连接成分、使用完整标点，不要逐词硬译或写成没有标点的长串；不要夹带沪语语气词。"
    "本地的建筑、吃食、称谓等文化专有名词可以采用普通话常见说法，也可以保留原词，但不要把词典释义生硬地拼进句子里。"
    "只返回JSON，不要解释。"
)


class BailianAstError(Exception):
    """AST API failure shaped like providers.ProviderError.to_dict()."""

    def __init__(self, code: str, message: str, stage: str = "ast"):
        super().__init__(message)
        self.code = code
        self.message = message
        self.stage = stage

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "stage": self.stage}


def _wav_bytes(audio_bytes: bytes) -> bytes:
    """Convert arbitrary uploaded audio (wav/webm/mp3/...) to 16k mono PCM wav."""
    if not audio_bytes:
        raise BailianAstError("AST_EMPTY_AUDIO", "音频内容为空，无法调用百炼 AST。")
    from .asr_engine import SAMPLE_RATE, _read_audio_bytes
    import soundfile as sf

    try:
        samples = _read_audio_bytes(audio_bytes)
    except Exception as exc:  # noqa: BLE001
        raise BailianAstError("AST_BAD_AUDIO", f"音频解码失败：{exc}") from exc
    if len(samples) == 0:
        raise BailianAstError("AST_EMPTY_AUDIO", "没有读取到有效音频内容。")
    max_samples = int(MAX_AUDIO_SECONDS * SAMPLE_RATE)
    if len(samples) > max_samples:
        raise BailianAstError(
            "AST_AUDIO_TOO_LONG",
            f"百炼 AST 单次最多处理约 {int(MAX_AUDIO_SECONDS)} 秒音频，请分段后再试。",
        )
    buf = io.BytesIO()
    sf.write(buf, samples, SAMPLE_RATE, format="WAV", subtype="PCM_16")
    wav = buf.getvalue()
    if len(wav) > MAX_WAV_BYTES:
        raise BailianAstError("AST_AUDIO_TOO_LARGE", "音频文件过大，请缩短后重试。")
    return wav


def _parse_json_content(content: str) -> tuple[str, str]:
    """Robustly parse the model's JSON content into (transcript, translation)."""
    text = (content or "").strip()
    if not text:
        return "", ""
    # Remove markdown code fences if a model wraps its JSON.
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    obj: Any = None
    try:
        obj = json.loads(text)
    except (TypeError, ValueError):
        match = re.search(r"\{.*\}", text, flags=re.S)
        if match:
            try:
                obj = json.loads(match.group(0))
            except (TypeError, ValueError):
                obj = None
    if isinstance(obj, dict):
        transcript = str(obj.get("transcript") or obj.get("asr") or "").strip()
        translation = str(obj.get("translation") or obj.get("mandarin") or "").strip()
        if translation or transcript:
            return transcript, translation
    # Fallback: treat plain text answer as translation only.
    return "", text


async def translate_audio(
    audio_bytes: bytes,
    filename: str = "audio.wav",
    mime: str | None = None,
) -> dict[str, Any]:
    """Call DashScope multimodal model for Wu audio -> Mandarin AST.

    Returns ``{"transcript", "translation", "model", "timing_ms", "usage"}``.
    Raises ``BailianAstError`` with a user-readable message on failure.
    """
    start = time.perf_counter()
    key = (os.getenv("DASHSCOPE_API_KEY") or "").strip()
    if not key:
        raise BailianAstError(
            "AST_NO_KEY",
            "未配置 DASHSCOPE_API_KEY，无法使用百炼 AST；请切回本地 ASR+LLM。",
        )
    base = (os.getenv("WUTALK_AST_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
    model = (os.getenv("WUTALK_AST_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL
    try:
        timeout = float(os.getenv("WUTALK_AST_TIMEOUT") or DEFAULT_TIMEOUT)
    except ValueError:
        timeout = DEFAULT_TIMEOUT

    wav = await asyncio.to_thread(_wav_bytes, audio_bytes)
    b64 = base64.b64encode(wav).decode("ascii")
    payload = {
        "model": model,
        "modalities": ["text"],
        "messages": [{
            "role": "user",
            "content": [
                {"type": "input_audio",
                 "input_audio": {"data": "data:audio/wav;base64," + b64, "format": "wav"}},
                {"type": "text", "text": AST_PROMPT},
            ],
        }],
    }
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(timeout, connect=5.0)) as client:
            resp = await client.post(base + "/chat/completions", headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise BailianAstError("AST_TIMEOUT", f"百炼 AST 响应超时（{timeout:g}s），请重试或切回本地链路。") from exc
    except httpx.HTTPError as exc:
        raise BailianAstError("AST_UNAVAILABLE", f"无法连接百炼 AST 服务：{type(exc).__name__}") from exc
    if resp.status_code >= 400:
        detail = resp.text[:300].replace("\n", " ")
        lower = detail.lower()
        if ("arrearage" in lower or "overdue" in lower or "good standing" in lower
                or "access denied" in lower):
            raise BailianAstError(
                "AST_ACCOUNT_UNAVAILABLE",
                "百炼账号当前欠费或不可用，请充值/更换 DASHSCOPE_API_KEY，或切回本地 ASR+LLM。",
            )
        raise BailianAstError("AST_HTTP_ERROR", f"百炼 AST 返回 HTTP {resp.status_code}：{detail}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise BailianAstError("AST_BAD_RESPONSE", "百炼 AST 返回了无法解析的内容。") from exc
    try:
        message = data["choices"][0]["message"]
        content = message.get("content") or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise BailianAstError("AST_BAD_RESPONSE", "百炼 AST 返回结构缺少 choices/message。") from exc
    transcript, translation = _parse_json_content(content)
    if not transcript and not translation:
        raise BailianAstError("AST_EMPTY_RESULT", "百炼 AST 没有返回转写或翻译结果。")
    return {
        "transcript": transcript,
        "translation": translation or transcript,
        "model": str(data.get("model") or model),
        "timing_ms": round((time.perf_counter() - start) * 1000, 1),
        "usage": data.get("usage") or {},
        "filename": filename,
        "mime": mime,
    }
