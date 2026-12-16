# -*- coding: utf-8 -*-
"""Run the released WenetSpeech-Wu u2++ (sherpa-onnx int8 CTC) over the FULL
official ASR benchmark (4851 utts) reading wavs dumped by dump_full_wav.py.
Resumable via full_results.csv."""
import os, csv, time, sys
import soundfile as sf
import sherpa_onnx
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(ROOT, "model", "model.int8.onnx")
TOKENS = os.path.join(ROOT, "model", "tokens.txt")
WAVDIR = os.path.join(ROOT, "full_wav")
OUT = os.path.join(ROOT, "full_results.csv")

done = set(); valid_rows = []
if os.path.exists(OUT):
    for line in open(OUT, encoding="utf-8-sig", errors="ignore").read().splitlines():
        if line.startswith("utt_id"): continue
        parts = line.split(",")
        if len(parts) == 4:
            valid_rows.append(parts); done.add(parts[0])
with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f); w.writerow(["utt_id", "ref", "hyp", "dur"]); w.writerows(valid_rows)
print("resume with", len(done), "done", flush=True)

# reference labels
tbl = pq.read_table(os.path.join(ROOT, "asr.parquet"), columns=["utt_id", "label"])
labels = dict(zip(tbl["utt_id"].to_pylist(), tbl["label"].to_pylist()))
del tbl

rec = sherpa_onnx.OfflineRecognizer.from_wenet_ctc(
    model=MODEL, tokens=TOKENS, num_threads=6, sample_rate=16000,
    feature_dim=80, decoding_method="greedy_search", provider="cpu")

uids = sorted(os.listdir(WAVDIR))
t0 = time.time(); n = 0
f = open(OUT, "a", newline="", encoding="utf-8-sig"); w = csv.writer(f)
for uid in uids:
    if not uid.endswith(".wav"): continue
    key = uid[:-4]
    if key in done: continue
    samples, sr = sf.read(os.path.join(WAVDIR, uid), dtype="float32")
    if samples.ndim > 1: samples = samples.mean(axis=1)
    s = rec.create_stream(); s.accept_waveform(sr, samples); rec.decode_stream(s)
    w.writerow([key, labels.get(key, ""), s.result.text, round(len(samples)/sr, 2)])
    n += 1
    if n % 100 == 0:
        f.flush(); print(f"+{n}/{len(uids)-len(done)} elapsed {time.time()-t0:.0f}s", flush=True)
f.close()
print("DONE +%d in %.0fs" % (n, time.time() - t0), flush=True)
