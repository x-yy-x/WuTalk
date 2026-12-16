# -*- coding: utf-8 -*-
"""Member A — Wu TTS service (CosyVoice2-Wu-SFT, zero-shot).

Runs in the dedicated venv (Python 3.13 + system torch CUDA, see
app/tts_service/README.md). Start on port 8002:

    app/tts_service/venv313/Scripts/python.exe -m uvicorn app.backend.tts_service:app --port 8002

Env vars (all optional):
    WUTALK_TTS_MODEL_DIR   dir of CosyVoice2-Wu-SFT (llm.pt = SFT.pt)
    WUTALK_TTS_PROMPT_WAV  prompt wav for zero-shot voice cloning
    WUTALK_TTS_PROMPT_TEXT transcript of the prompt wav
    WUTALK_TTS_OUT_DIR     where generated wav files are written
    WUTALK_TTS_FP16        1 (default) / 0

Endpoints:
    GET  /health
    POST /api/tts           {"wu_text": "...", "style": null}
    GET  /api/tts/files/{name}
"""
import os
import sys
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TTS_HOME = os.path.join(ROOT, "app", "tts_service")
COSY_DIR = os.path.join(TTS_HOME, "upstream", "Generation", "CosyVoice")
MATCHA_DIR = os.path.join(COSY_DIR, "third_party", "Matcha-TTS")
for p in (COSY_DIR, MATCHA_DIR):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)

DEFAULT_MODEL_DIR = os.environ.get(
    "WUTALK_TTS_MODEL_DIR",
    os.path.join(TTS_HOME, "pretrained_models", "CosyVoice2-Wu-SFT"),
)
DEFAULT_PROMPT_WAV = os.environ.get(
    "WUTALK_TTS_PROMPT_WAV",
    os.path.join(ROOT, "data", "tts_prompt", "prompt.wav"),
)
DEFAULT_PROMPT_TEXT = os.environ.get(
    "WUTALK_TTS_PROMPT_TEXT",
    "最少辰光阿拉是做撒呃喃，有钞票就是到银行里保本保息。",
)
OUT_DIR = os.environ.get(
    "WUTALK_TTS_OUT_DIR", os.path.join(TTS_HOME, "outputs")
)
os.makedirs(OUT_DIR, exist_ok=True)

app = FastAPI(title="WuTalk TTS Service (Member A)", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)

_state = {"model": None, "load_error": None, "load_ms": None}


def _patch_torchaudio_load():
    """torchaudio>=2.9 delegates load() to torchcodec; use soundfile directly."""
    import torch
    import torchaudio
    import soundfile as sf

    if getattr(torchaudio, "_wutalk_patched", False):
        return

    def _ta_load(uri, *args, **kwargs):
        data, sr = sf.read(str(uri), dtype="float32", always_2d=True)
        return torch.from_numpy(data.T.copy()), sr

    torchaudio.load = _ta_load
    torchaudio._wutalk_patched = True


def _ensure_model():
    if _state["model"] is not None:
        return _state["model"]
    if _state["load_error"] is not None:
        raise RuntimeError(_state["load_error"])
    try:
        _patch_torchaudio_load()
        from cosyvoice.cli.cosyvoice import CosyVoice2
    except Exception as e:
        _state["load_error"] = f"cosyvoice import failed: {e}"
        raise RuntimeError(_state["load_error"])
    if not os.path.isdir(DEFAULT_MODEL_DIR):
        _state["load_error"] = f"TTS model dir not found: {DEFAULT_MODEL_DIR}"
        raise RuntimeError(_state["load_error"])
    fp16 = os.environ.get("WUTALK_TTS_FP16", "1") != "0"
    t0 = time.perf_counter()
    try:
        _state["model"] = CosyVoice2(
            DEFAULT_MODEL_DIR, load_jit=False, load_trt=False, load_vllm=False, fp16=fp16
        )
    except Exception as e:
        _state["load_error"] = f"CosyVoice2 init failed: {type(e).__name__}: {e}"
        raise RuntimeError(_state["load_error"])
    _state["load_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return _state["model"]


def _synthesize(wu_text: str):
    import numpy as np
    import soundfile as sf

    cv = _ensure_model()
    if not os.path.exists(DEFAULT_PROMPT_WAV):
        raise FileNotFoundError(f"prompt wav not found: {DEFAULT_PROMPT_WAV}")
    t0 = time.perf_counter()
    name = f"tts_{uuid.uuid4().hex[:10]}.wav"
    out_path = os.path.join(OUT_DIR, name)
    chunks = []
    sr = cv.sample_rate
    for j in cv.inference_zero_shot(wu_text, DEFAULT_PROMPT_TEXT, DEFAULT_PROMPT_WAV, stream=False):
        speech = j["tts_speech"]
        if hasattr(speech, "detach"):
            speech = speech.detach().cpu().numpy()
        audio = np.asarray(speech, dtype=np.float32).squeeze()
        chunks.append(audio)
    if not chunks:
        raise RuntimeError("CosyVoice2 returned no audio")
    audio = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
    sf.write(out_path, audio, sr)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    duration = round(len(audio) / sr, 2)
    return name, elapsed_ms, duration


def _err(code: str, message: str, status: int = 400):
    return JSONResponse(status_code=status,
                        content={"tts_audio_url": None, "error": {"code": code, "message": message}})


@app.get("/health")
def health():
    return {
        "status": "ok" if _state["model"] is not None else "not_loaded",
        "model_dir": DEFAULT_MODEL_DIR,
        "model_dir_exists": os.path.isdir(DEFAULT_MODEL_DIR),
        "prompt_wav_exists": os.path.exists(DEFAULT_PROMPT_WAV),
        "loaded": _state["model"] is not None,
        "load_ms": _state["load_ms"],
        "load_error": _state["load_error"],
    }


@app.post("/api/tts")
async def tts(request: Request):
    try:
        body = await request.json()
    except Exception as e:
        return _err("BAD_REQUEST", f"invalid JSON: {e}")
    text = (body.get("wu_text") or body.get("text") or "").strip()
    if not text:
        return _err("EMPTY_TEXT", "`wu_text` is required")
    try:
        name, elapsed_ms, duration = await run_in_threadpool(_synthesize, text)
    except FileNotFoundError as e:
        return _err("MODEL_MISSING", str(e), 503)
    except RuntimeError as e:
        return _err("TTS_UNAVAILABLE", str(e), 503)
    except Exception as e:
        return _err("TTS_FAILED", f"{type(e).__name__}: {e}", 500)
    return {
        "tts_audio_url": f"/api/tts/files/{name}",
        "timing_ms": elapsed_ms,
        "duration_s": duration,
        "error": None,
    }


@app.get("/api/tts/files/{name}")
def get_file(name: str):
    if "/" in name or "\\" in name or ".." in name:
        return _err("BAD_NAME", "invalid file name", 400)
    path = os.path.join(OUT_DIR, name)
    if not os.path.exists(path):
        return _err("NOT_FOUND", "file not found", 404)
    return FileResponse(path, media_type="audio/wav", filename=name)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.backend.tts_service:app", host="0.0.0.0", port=8002)
