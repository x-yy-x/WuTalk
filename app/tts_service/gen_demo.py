# -*- coding: utf-8 -*-
"""Generate a few demo TTS clips with CosyVoice2-Wu-SFT into samples/tts_demo/
Run:
    app/tts_service/venv313/Scripts/python.exe app/tts_service/gen_demo.py
"""
import csv
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "samples", "tts_demo")
os.makedirs(OUT, exist_ok=True)
os.environ["WUTALK_TTS_OUT_DIR"] = OUT
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app.backend.tts_service import _ensure_model, _synthesize  # noqa: E402

TEXTS = [
    ("food", "阿姨，今朝还有豇豆炒肉伐？"),
    ("daily", "侬好，今朝天气老好额，阿拉出去白相一记好伐？"),
    ("family", "阿拉屋里向养了一只小猫，伊老欢喜晒太阳个。"),
    ("community", "侬先拿身份证过来，再去窗口登记，晓得了伐？"),
]

t0 = time.time()
_ensure_model()
print("model ready in %.1fs" % (time.time() - t0), flush=True)

rows = []
for tag, text in TEXTS:
    t1 = time.time()
    name, elapsed_ms, duration = _synthesize(text)
    src = os.path.join(OUT, name)
    dst = os.path.join(OUT, f"{tag}.wav")
    if os.path.exists(dst):
        os.remove(dst)
    os.replace(src, dst)
    rows.append({"file": f"samples/tts_demo/{tag}.wav", "tag": tag, "wu_text": text,
                 "duration_s": duration, "synth_ms": elapsed_ms})
    print(f"{tag}: {duration}s audio in {elapsed_ms}ms (wall {time.time()-t1:.1f}s)", flush=True)

with open(os.path.join(OUT, "manifest.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
print("saved", OUT)
