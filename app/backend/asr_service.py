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
import os
import time
from typing import Optional

from fastapi import FastAPI, Request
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
