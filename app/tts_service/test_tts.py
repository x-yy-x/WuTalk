# -*- coding: utf-8 -*-
"""Smoke test for CosyVoice2-Wu-SFT zero-shot TTS.
Run with the dedicated venv:
    app/tts_service/venv313/Scripts/python.exe app/tts_service/test_tts.py "侬好"
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
COSY = os.path.join(HERE, "upstream", "Generation", "CosyVoice")
MATCHA = os.path.join(COSY, "third_party", "Matcha-TTS")
for p in (COSY, MATCHA):
    if p not in sys.path:
        sys.path.insert(0, p)

import torch
import torchaudio
import soundfile as _sf


def _ta_load(uri, *args, **kwargs):
    data, sr = _sf.read(str(uri), dtype='float32', always_2d=True)
    return torch.from_numpy(data.T.copy()), sr


torchaudio.load = _ta_load
from cosyvoice.cli.cosyvoice import CosyVoice2
from cosyvoice.utils.file_utils import load_wav
import torchaudio

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
MODEL_DIR = os.path.join(HERE, "pretrained_models", "CosyVoice2-Wu-SFT")
PROMPT_WAV = os.path.join(ROOT, "data", "tts_prompt", "prompt.wav")
PROMPT_TEXT = "最少辰光阿拉是做撒呃喃，有钞票就是到银行里保本保息。"
OUT_DIR = os.path.join(HERE, "out")
os.makedirs(OUT_DIR, exist_ok=True)

text = sys.argv[1] if len(sys.argv) > 1 else "阿拉屋里向养了一只小猫，伊老欢喜晒太阳的，每日下半天总归蹲辣窗口。"
print("torch", torch.__version__, "cuda", torch.cuda.is_available(), flush=True)
t0 = time.time()
cv = CosyVoice2(MODEL_DIR, load_jit=False, load_trt=False, load_vllm=False, fp16=True)
print("model loaded in %.1fs" % (time.time() - t0), flush=True)
t0 = time.time()
n = 0
for i, j in enumerate(cv.inference_zero_shot(text, PROMPT_TEXT, PROMPT_WAV, stream=False)):
    out = os.path.join(OUT_DIR, f"test_{i}.wav")
    _sf.write(out, j["tts_speech"].squeeze(0).detach().cpu().numpy(), cv.sample_rate)
    n += 1
    print("saved", out, j["tts_speech"].shape, "elapsed %.1fs" % (time.time() - t0), flush=True)
print("done chunks", n, "total %.1fs" % (time.time() - t0), "peak VRAM MB", round(torch.cuda.max_memory_allocated() / 1e6) if torch.cuda.is_available() else "NA", flush=True)
