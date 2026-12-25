# -*- coding: utf-8 -*-
"""Member A — Speech service (ASR + baseline translation).

Run (port 8001):
    cd WuTalk
    python -m uvicorn app.backend.asr_service:app --host 0.0.0.0 --port 8001

Endpoints:
    GET  /health
    POST /api/asr        multipart `file` OR JSON {"audio_base64": "..."}
    POST /api/translate  {"text": "...", "direction": "wu2cmn"|"cmn2wu", "style": "..."}
"""
import base64
import json
import os
import time
from typing import Optional

import numpy as np
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .asr_engine import ASREngine
from .dialect import clean_text, detect_language, mandarin_to_wu, wu_to_mandarin

app = FastAPI(title="WuTalk Speech Service (Member A)", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)

engine = ASREngine()


def _err(code: str, message: str, status: int = 400):
    return JSONResponse(
        status_code=status,
        content={"asr": None, "understanding": None, "generation": None,
                 "error": {"code": code, "message": message}},
    )


@app.get("/health")
def health():
    model_ok = os.path.exists(engine.model_path) and os.path.exists(engine.tokens_path)
    return {
        "status": "ok" if model_ok else "model_missing",
        "model_path": engine.model_path,
        "model_exists": os.path.exists(engine.model_path),
        "tokens_exists": os.path.exists(engine.tokens_path),
        "num_threads": engine.num_threads,
        "loaded": engine._rec is not None,
        "model_load_ms": engine.model_load_ms,
    }


@app.post("/api/asr")
async def asr(request: Request):
    """Accept either multipart/form-data (`file`) or JSON {"audio_base64": ...}."""
    ct = (request.headers.get("content-type") or "").lower()
    try:
        if ct.startswith("multipart/form-data"):
            form = await request.form()
            upload = form.get("file")
            if upload is None:
                return _err("MISSING_FILE", "multipart form must contain `file`")
            data = await upload.read()
            filename = getattr(upload, "filename", None)
        else:
            body = await request.json()
            b64 = body.get("audio_base64")
            if not b64:
                return _err("MISSING_AUDIO", "JSON body must contain `audio_base64`")
            if "," in b64 and b64.strip().startswith("data:"):
                b64 = b64.split(",", 1)[1]
            data = base64.b64decode(b64)
            filename = body.get("filename")
    except Exception as e:
        return _err("BAD_REQUEST", f"failed to read audio: {e}")

    if not data:
        return _err("EMPTY_AUDIO", "uploaded audio is empty")

    try:
        result = await run_in_threadpool(engine.recognize, data)
    except FileNotFoundError as e:
        return _err("MODEL_MISSING", str(e), 503)
    except Exception as e:
        return _err("ASR_FAILED", f"{type(e).__name__}: {e}", 500)

    result["filename"] = filename
    return {"asr": result, "understanding": None, "generation": None, "error": None}


@app.post("/api/translate")
async def translate(request: Request):
    """Rule-based baseline translation (Member A); LLM refinement belongs to B."""
    try:
        body = await request.json()
    except Exception as e:
        return _err("BAD_REQUEST", f"invalid JSON: {e}")
    text = body.get("text") or ""
    direction = body.get("direction") or "wu2cmn"
    style = body.get("style") or "casual"
    if not text.strip():
        return _err("EMPTY_TEXT", "`text` is required")

    if direction == "wu2cmn":
        mandarin = wu_to_mandarin(text)
        return {
            "direction": direction,
            "text": text,
            "translation": mandarin,
            "language": detect_language(text),
            "asr": {"mandarin": mandarin, "normalized_text": clean_text(text)},
            "error": None,
        }
    if direction == "cmn2wu":
        wu_text = mandarin_to_wu(text)
        return {
            "direction": direction,
            "text": text,
            "translation": wu_text,
            "generation": {
                "wu_text": wu_text,
                "style": style,
                "note": "规则词典基线（A）；自然度可由成员 B 的 LLM 模块润色",
            },
            "error": None,
        }
    return _err("BAD_DIRECTION", "direction must be wu2cmn or cmn2wu")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.backend.asr_service:app", host="0.0.0.0", port=8001)


# ---------------------------------------------------------------- streaming ---
STREAM_SAMPLE_RATE = 16000
STREAM_MAX_SECONDS = 30.0
PARTIAL_INTERVAL_S = float(os.getenv("WUTALK_ASR_PARTIAL_INTERVAL", "0.5"))
PARTIAL_MIN_AUDIO_S = 0.35


def _common_prefix_len(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


@app.websocket("/ws/asr")
async def ws_asr(ws: WebSocket):
    """准实时流式识别：客户端发送 16k 单声道 int16 PCM 二进制帧；
    服务端按 ~0.5s 节流对累积音频重解码，返回稳定的实时字幕；收到
    {"type":"end"} 后返回完整 asr 结果（含声学置信度/低置信片段）。"""
    await ws.accept()
    chunks: list[np.ndarray] = []
    sample_count = 0
    stable = ""
    last_text = ""
    last_decode = 0.0
    started = time.perf_counter()
    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            raw = msg.get("bytes")
            if raw is not None:
                if len(raw) < 2:
                    continue
                arr = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
                if arr.size == 0:
                    continue
                chunks.append(arr)
                sample_count += int(arr.size)
                dur = sample_count / STREAM_SAMPLE_RATE
                now = time.perf_counter()
                if (dur >= PARTIAL_MIN_AUDIO_S and now - last_decode >= PARTIAL_INTERVAL_S
                        and dur <= STREAM_MAX_SECONDS * 2):
                    samples = np.concatenate(chunks)
                    if samples.size > STREAM_SAMPLE_RATE * STREAM_MAX_SECONDS:
                        samples = samples[-int(STREAM_SAMPLE_RATE * STREAM_MAX_SECONDS):]
                    t0 = time.perf_counter()
                    try:
                        text, _tokens = await run_in_threadpool(engine.decode_partial, samples)
                    except Exception as e:  # noqa: BLE001
                        await ws.send_json({"type": "error", "message": f"{type(e).__name__}: {e}"})
                        continue
                    decode_ms = round((time.perf_counter() - t0) * 1000, 1)
                    last_decode = time.perf_counter()
                    if text:
                        # stable 只增不减：只有当前后两次解码在已有 stable 之后仍一致时才继续冻结
                        if last_text and text.startswith(stable):
                            cp = _common_prefix_len(last_text, text)
                            if cp > len(stable):
                                stable = text[:cp]
                        last_text = text
                    await ws.send_json({
                        "type": "partial", "text": text, "stable": stable,
                        "partial": text[len(stable):] if text.startswith(stable) else text,
                        "elapsed_ms": round(dur * 1000), "decode_ms": decode_ms,
                    })
                continue
            text_msg = msg.get("text")
            if text_msg is not None:
                try:
                    data = json.loads(text_msg)
                except ValueError:
                    continue
                kind = data.get("type")
                if kind == "ping":
                    await ws.send_json({"type": "pong"})
                elif kind == "end":
                    samples = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
                    if samples.size > STREAM_SAMPLE_RATE * STREAM_MAX_SECONDS:
                        samples = samples[-int(STREAM_SAMPLE_RATE * STREAM_MAX_SECONDS):]
                    try:
                        asr = await run_in_threadpool(engine.recognize_samples, samples)
                    except Exception as e:  # noqa: BLE001
                        await ws.send_json({"type": "error", "message": f"{type(e).__name__}: {e}"})
                        await ws.close()
                        break
                    await ws.send_json({
                        "type": "final", "asr": asr,
                        "elapsed_ms": round(sample_count / STREAM_SAMPLE_RATE * 1000),
                        "server_ms": round((time.perf_counter() - started) * 1000),
                    })
                    await ws.close()
                    break
    except WebSocketDisconnect:
        pass
    except Exception as e:  # noqa: BLE001
        try:
            await ws.send_json({"type": "error", "message": f"{type(e).__name__}: {e}"})
        except Exception:
            pass
