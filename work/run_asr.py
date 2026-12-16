# -*- coding: utf-8 -*-
"""Run the released WenetSpeech-Wu Conformer-U2pp-Wu (sherpa-onnx int8 CTC export)
on a stratified sample of the official ASR benchmark and compute CER stats."""
import os, json, csv, time, re, sys
import numpy as np, soundfile as sf
import sherpa_onnx

ROOT = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(ROOT, "model", "model.int8.onnx")
TOKENS = os.path.join(ROOT, "model", "tokens.txt")

meta = json.load(open(os.path.join(ROOT, "eval_meta.json"), encoding="utf-8"))
order = sorted(meta.keys())

rec = sherpa_onnx.OfflineRecognizer.from_wenet_ctc(
    model=MODEL, tokens=TOKENS, num_threads=6, sample_rate=16000,
    feature_dim=80, decoding_method="greedy_search", provider="cpu")

PUNCT = re.compile(r"[\s，。！？、；：,.!?;:\"'“”‘’（）()《》〈〉…—\-~·]+")
def norm(s):
    return PUNCT.sub("", s or "")

t0 = time.time()
out = []
for i, uid in enumerate(order):
    path = os.path.join(ROOT, "eval_wav", uid + ".wav")
    samples, sr = sf.read(path, dtype="float32")
    if samples.ndim > 1:
        samples = samples.mean(axis=1)
    stream = rec.create_stream()
    stream.accept_waveform(sr, samples)
    rec.decode_stream(stream)
    hyp = stream.result.text
    r = meta[uid]
    out.append({"utt_id": uid, "cat": r["cat"], "wu_score": r["wu_score"], "mand_score": r["mand_score"],
                "ref": norm(r["label"]), "hyp": norm(hyp), "dur": round(len(samples) / sr, 2), "ref_raw": r["label"]})
    if (i + 1) % 25 == 0:
        print(f"{i+1}/{len(order)} elapsed {time.time()-t0:.0f}s", flush=True)

with open(os.path.join(ROOT, "eval_results.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
    w.writeheader(); w.writerows(out)
print("saved", len(out), "in %.0fs" % (time.time() - t0))
