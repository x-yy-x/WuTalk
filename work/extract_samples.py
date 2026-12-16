# -*- coding: utf-8 -*-
"""Stream WenetSpeech-Wu-Bench ASR parquet, write a stratified evaluation subset
and a small set of typical example wav files."""
import os, csv, random, json
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.abspath(__file__))
PARQ = os.path.join(ROOT, "asr.parquet")
EVAL_DIR = os.path.join(ROOT, "eval_wav")
SAMPLE_DIR = os.path.join(ROOT, "..", "samples", "wav")
os.makedirs(EVAL_DIR, exist_ok=True)
os.makedirs(SAMPLE_DIR, exist_ok=True)

rows = list(csv.DictReader(open(os.path.join(ROOT, "bench_asr_categories.csv"), encoding="utf-8-sig")))
by_cat = {}
for r in rows:
    by_cat.setdefault(r["cat"], []).append(r)

rng = random.Random(42)
eval_pick = {}
for cat, n in [("wu_dominant", 100), ("code_mixed", 120), ("mandarin_only", 40), ("neutral", 40)]:
    cand = by_cat[cat]
    # sort by length to favour medium-length utterances and spread
    pick = rng.sample(cand, min(n, len(cand)))
    for r in pick:
        eval_pick[r["utt_id"]] = r

sample_pick = {}
for cat, n in [("wu_dominant", 8), ("code_mixed", 10), ("mandarin_only", 4), ("neutral", 3)]:
    cand = [r for r in by_cat[cat] if r["utt_id"] not in eval_pick]
    # prefer typical mid-length utterances (15-70 chars)
    cand = [r for r in cand if 15 <= len(r["label"]) <= 70] or cand
    for r in rng.sample(cand, min(n, len(cand))):
        sample_pick[r["utt_id"]] = r

want = set(eval_pick) | set(sample_pick)
print("eval", len(eval_pick), "samples", len(sample_pick), "want", len(want))

pf = pq.ParquetFile(PARQ)
found = 0
for batch in pf.iter_batches(batch_size=16, columns=["utt_id", "audio", "label"], use_threads=False):
    d = batch.to_pydict()
    for uid, audio, label in zip(d["utt_id"], d["audio"], d["label"]):
        if uid in want:
            if uid in eval_pick:
                open(os.path.join(EVAL_DIR, uid + ".wav"), "wb").write(audio)
            if uid in sample_pick:
                open(os.path.join(SAMPLE_DIR, uid + ".wav"), "wb").write(audio)
                sample_pick[uid]["ref"] = label
            found += 1
    if found == len(want):
        break
print("extracted", found)

with open(os.path.join(ROOT, "eval_meta.json"), "w", encoding="utf-8") as f:
    json.dump(eval_pick, f, ensure_ascii=False)
with open(os.path.join(ROOT, "sample_meta.json"), "w", encoding="utf-8") as f:
    json.dump(sample_pick, f, ensure_ascii=False)
