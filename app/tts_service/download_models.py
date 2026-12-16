# -*- coding: utf-8 -*-
"""Download the minimal CosyVoice2 base + CosyVoice2-Wu-SFT files into
app/tts_service/pretrained_models/CosyVoice2-Wu-SFT/ using ModelScope (fast
in mainland China) with HuggingFace-mirror fallback.

Usage: python app/tts_service/download_models.py
"""
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "pretrained_models", "CosyVoice2-Wu-SFT")
os.makedirs(OUT, exist_ok=True)

FILES = [
    # (remote path in repo, local path)
    ("CosyVoice2-Wu-SFT/SFT.pt", "llm.pt"),
    ("CosyVoice2/CosyVoice-BlankEN/config.json", "CosyVoice-BlankEN/config.json"),
    ("CosyVoice2/CosyVoice-BlankEN/generation_config.json", "CosyVoice-BlankEN/generation_config.json"),
    ("CosyVoice2/CosyVoice-BlankEN/merges.txt", "CosyVoice-BlankEN/merges.txt"),
    ("CosyVoice2/CosyVoice-BlankEN/model.safetensors", "CosyVoice-BlankEN/model.safetensors"),
    ("CosyVoice2/CosyVoice-BlankEN/tokenizer_config.json", "CosyVoice-BlankEN/tokenizer_config.json"),
    ("CosyVoice2/CosyVoice-BlankEN/vocab.json", "CosyVoice-BlankEN/vocab.json"),
    ("CosyVoice2/campplus.onnx", "campplus.onnx"),
    ("CosyVoice2/cosyvoice2.yaml", "cosyvoice2.yaml"),
    ("CosyVoice2/flow.pt", "flow.pt"),
    ("CosyVoice2/hift.pt", "hift.pt"),
    ("CosyVoice2/speech_tokenizer_v2.onnx", "speech_tokenizer_v2.onnx"),
]

MS = ("https://www.modelscope.cn/api/v1/models/ASLP-lab/"
      "WenetSpeech-Wu-Speech-Generation/repo?Revision=master&FilePath={path}")
HF = ("https://hf-mirror.com/ASLP-lab/WenetSpeech-Wu-Speech-Generation/"
      "resolve/main/{path}")


def download(url: str, dest: str):
    tmp = dest + ".part"
    pos = os.path.getsize(tmp) if os.path.exists(tmp) else 0
    headers = {"User-Agent": "Mozilla/5.0"}
    if pos > 0:
        headers["Range"] = f"bytes={pos}-"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "ab") as f:
        while True:
            chunk = r.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
    os.replace(tmp, dest)


def main():
    for remote, local in FILES:
        dest = os.path.join(OUT, local)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.exists(dest) and os.path.getsize(dest) > 0 and not os.path.exists(dest + ".part"):
            # assume complete if there is no .part marker; verified sizes on remote
            print("skip", local, os.path.getsize(dest), flush=True)
            continue
        t0 = time.time()
        ok = False
        for src in (MS, HF):
            url = src.format(path=urllib.parse_quote(remote)) if False else src.format(path=remote)
            try:
                print("download", remote, "->", local, flush=True)
                download(url, dest)
                ok = True
                break
            except Exception as e:
                print("  failed:", e, flush=True)
        if not ok:
            print("FAILED", local, flush=True)
            sys.exit(1)
        print("  done %s %.1f MB in %.0fs" % (local, os.path.getsize(dest) / 1e6, time.time() - t0), flush=True)
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
