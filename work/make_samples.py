# -*- coding: utf-8 -*-
"""Transcribe the 25 typical sample wavs and write samples/manifest.csv"""
import os, json, csv
import soundfile as sf
import sherpa_onnx
from lexicon import WU_WORDS, WU_CHARS, MAND_WORDS
from score import align

ROOT = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(ROOT, "..", "samples")
meta = json.load(open(os.path.join(ROOT, "sample_meta.json"), encoding="utf-8"))
rec = sherpa_onnx.OfflineRecognizer.from_wenet_ctc(
    model=os.path.join(ROOT, "model", "model.int8.onnx"),
    tokens=os.path.join(ROOT, "model", "tokens.txt"),
    num_threads=4, sample_rate=16000, feature_dim=80, decoding_method="greedy_search")

order = ["wu_dominant", "code_mixed", "mandarin_only", "neutral"]
items = sorted(meta.values(), key=lambda r: (order.index(r["cat"]), r["utt_id"]))
rows = []
for r in items:
    uid = r["utt_id"]
    wav = os.path.join(SAMPLES, "wav", uid + ".wav")
    samples, sr = sf.read(wav, dtype="float32")
    if samples.ndim > 1: samples = samples.mean(axis=1)
    s = rec.create_stream(); s.accept_waveform(sr, samples); rec.decode_stream(s)
    hyp = s.result.text
    ref = r["label"]
    ops, dist = align(ref, hyp)
    cer = dist / max(1, len(ref))
    wu_terms = sorted({w for w in WU_WORDS if w in ref})
    mand_terms = sorted({w for w in MAND_WORDS if w in ref})
    rows.append({
        "file": f"samples/wav/{uid}.wav", "utt_id": uid, "category": r["cat"],
        "duration_s": round(len(samples) / sr, 2), "ref": ref, "hyp": hyp,
        "cer": round(cer, 3), "wu_terms": " / ".join(wu_terms), "mandarin_terms": " / ".join(mand_terms),
    })
with open(os.path.join(SAMPLES, "manifest.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
print("wrote", len(rows), "samples; mean CER %.4f" % (sum(r["cer"] for r in rows)/len(rows)))
for r in rows[:5]:
    print(r["category"], "|", r["ref"][:40], "->", r["hyp"][:40])
