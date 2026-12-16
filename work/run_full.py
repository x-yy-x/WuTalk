# -*- coding: utf-8 -*-
"""Run the released WenetSpeech-Wu u2++ (sherpa-onnx int8 CTC) over the FULL
official ASR benchmark (4851 utts, 9.75h) by streaming the parquet.
Resumable: skips utt_ids already present in full_results.csv."""
import os, csv, time, io, gc, sys
import soundfile as sf
import pyarrow as pa, pyarrow.parquet as pq
import sherpa_onnx

ROOT = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(ROOT, "model", "model.int8.onnx")
TOKENS = os.path.join(ROOT, "model", "tokens.txt")
PARQ = os.path.join(ROOT, "asr.parquet")
OUT = os.path.join(ROOT, "full_results.csv")

done = set()
valid_rows = []
if os.path.exists(OUT):
    for line in open(OUT, encoding="utf-8-sig", errors="ignore").read().splitlines():
        if line.startswith("utt_id"): continue
        parts = line.split(",")
        if len(parts) == 4:
            valid_rows.append(parts)
            done.add(parts[0])
if valid_rows:
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["utt_id", "ref", "hyp", "dur"]); w.writerows(valid_rows)
print("resume with", len(done), "done", flush=True)

rec = sherpa_onnx.OfflineRecognizer.from_wenet_ctc(
    model=MODEL, tokens=TOKENS, num_threads=4, sample_rate=16000,
    feature_dim=80, decoding_method="greedy_search", provider="cpu")

pf = pq.ParquetFile(PARQ)
t0 = time.time()
pool = pa.default_memory_pool()
f = open(OUT, "a", newline="", encoding="utf-8-sig")
w = csv.writer(f)
n = 0
for batch in pf.iter_batches(batch_size=8, columns=["utt_id", "audio", "label"], use_threads=False):
    d = batch.to_pydict()
    for uid, audio, label in zip(d["utt_id"], d["audio"], d["label"]):
        if uid in done:
            continue
        samples, sr = sf.read(io.BytesIO(audio), dtype="float32")
        if samples.ndim > 1: samples = samples.mean(axis=1)
        s = rec.create_stream(); s.accept_waveform(sr, samples); rec.decode_stream(s)
        w.writerow([uid, label, s.result.text, round(len(samples)/sr, 2)])
        n += 1
    f.flush()
    del batch, d
    gc.collect(); pool.release_unused()
    if n % 200 < 8:
        print(f"+{n} / {4851-len(done)}  elapsed {time.time()-t0:.0f}s", flush=True)
f.close()
print("DONE +%d in %.0fs" % (n, time.time() - t0), flush=True)
