# -*- coding: utf-8 -*-
"""Dump all 4851 benchmark wavs to work/full_wav/ (streaming), then exit to free memory."""
import os, csv
import pyarrow.parquet as pq
ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "full_wav")
os.makedirs(OUT, exist_ok=True)
pf = pq.ParquetFile(os.path.join(ROOT, "asr.parquet"))
n = 0
for batch in pf.iter_batches(batch_size=8, columns=["utt_id", "audio"], use_threads=False):
    d = batch.to_pydict()
    for uid, audio in zip(d["utt_id"], d["audio"]):
        p = os.path.join(OUT, uid + ".wav")
        if not os.path.exists(p):
            open(p, "wb").write(audio)
        n += 1
print("dumped/checked", n)
