# -*- coding: utf-8 -*-
"""CER scoring + Wu-specific-vocabulary accuracy.
Usage: py score.py [results.csv]   (default: eval_results.csv)"""
import csv, os, sys
from collections import defaultdict, Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lexicon import WU_WORDS, WU_CHARS

ROOT = os.path.dirname(os.path.abspath(__file__))

def mark_wu(ref):
    mask = [False] * len(ref)
    for w in WU_WORDS:
        start = 0
        while True:
            i = ref.find(w, start)
            if i < 0:
                break
            for k in range(i, i + len(w)):
                mask[k] = True
            start = i + 1
    for i, c in enumerate(ref):
        if c in WU_CHARS:
            mask[i] = True
    return mask

def align(ref, hyp):
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1): d[i][0] = i
    for j in range(1, m + 1): d[0][j] = j
    for i in range(1, n + 1):
        ri = ref[i - 1]
        for j in range(1, m + 1):
            cost = 0 if ri == hyp[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
    ops = []
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and d[i][j] == d[i - 1][j - 1] + (0 if ref[i - 1] == hyp[j - 1] else 1):
            ops.append(("M" if ref[i - 1] == hyp[j - 1] else "S", i - 1, j - 1)); i -= 1; j -= 1
        elif i > 0 and d[i][j] == d[i - 1][j] + 1:
            ops.append(("D", i - 1, None)); i -= 1
        else:
            ops.append(("I", None, j - 1)); j -= 1
    ops.reverse()
    return ops, d[n][m]

def fmt(st):
    return (f"utt={st['utt']:4d} dur={st['dur']/3600:.2f}h ref_chars={st['ref']:6d} "
            f"CER={100*st['err']/max(1,st['ref']):5.2f}% (S{st['sub']}/D{st['del']}/I{st['ins']})")

def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "eval_results.csv")
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    cat_csv = os.path.join(ROOT, "bench_asr_categories.csv")
    cats = {r["utt_id"]: r for r in csv.DictReader(open(cat_csv, encoding="utf-8-sig"))}
    for r in rows:
        if "cat" not in r or not r.get("cat"):
            r["cat"] = cats[r["utt_id"]]["cat"]
        if "dur" not in r or not r.get("dur"):
            r["dur"] = "0"
    print("file:", os.path.basename(path), "utts:", len(rows),
          "total dur(h): %.2f" % (sum(float(r["dur"]) for r in rows) / 3600))

    cat_stats = defaultdict(lambda: {"utt": 0, "dur": 0.0, "ref": 0, "err": 0, "sub": 0, "del": 0, "ins": 0})
    wu_char = {"total": 0, "err": 0, "sub": 0, "del": 0}
    other_char = {"total": 0, "err": 0}
    err_pairs = Counter()
    # word-level stats for Wu multi-char words (len>=2)
    word_stats = defaultdict(lambda: [0, 0])  # word -> [occurrences, fully_correct]
    all_ops = []
    for r in rows:
        ref, hyp = r["ref"], r["hyp"]
        ops, dist = align(ref, hyp)
        all_ops.append((ref, ops))
        st = cat_stats[r["cat"]]
        st["utt"] += 1; st["dur"] += float(r["dur"]); st["ref"] += len(ref); st["err"] += dist
        for op, i, j in ops:
            if op == "S": st["sub"] += 1
            elif op == "D": st["del"] += 1
            elif op == "I": st["ins"] += 1
        mask = mark_wu(ref)
        for op, i, j in ops:
            if i is not None:
                is_wu = mask[i]
                if op != "M":
                    err_pairs[(ref[i], hyp[j] if op == "S" else "<del>")] += 1
                if is_wu:
                    wu_char["total"] += 1
                    if op != "M":
                        wu_char["err"] += 1
                        if op == "S": wu_char["sub"] += 1
                        else: wu_char["del"] += 1
                else:
                    other_char["total"] += 1
                    if op != "M": other_char["err"] += 1

    # word-level exact-match rate for Wu words (Occurrence counted if all its chars matched)
    for ref, ops in all_ops:
        status = {}
        for op, i, j in ops:
            if i is not None:
                status[i] = op
        for w in WU_WORDS:
            if len(w) < 2: continue
            start = 0
            while True:
                k = ref.find(w, start)
                if k < 0: break
                ok = all(status.get(k + t) == "M" for t in range(len(w)))
                word_stats[w][0] += 1
                if ok: word_stats[w][1] += 1
                start = k + 1

    print("\n== CER by heuristic category")
    order = ["wu_dominant", "code_mixed", "mandarin_only", "neutral"]
    for c in order:
        if c in cat_stats: print(f"{c:14s} {fmt(cat_stats[c])}")
    tot = defaultdict(int)
    for st in cat_stats.values():
        for k in ["utt", "dur", "ref", "err", "sub", "del", "ins"]: tot[k] += st[k]
    print(f"{'ALL':14s} {fmt(tot)}")

    print("\n== Ref-character accuracy on Wu-specific lexicon chars")
    print(f"Wu-lexicon chars: {wu_char['total']}  errors {wu_char['err']}  -> char accuracy "
          f"{100*(1-wu_char['err']/max(1,wu_char['total'])):.2f}%  (S{wu_char['sub']}/D{wu_char['del']})")
    print(f"Other ref chars : {other_char['total']}  errors {other_char['err']}  -> char accuracy "
          f"{100*(1-other_char['err']/max(1,other_char['total'])):.2f}%")

    print("\n== Exact-match accuracy of frequent multi-char Wu words (occ>=10)")
    for w, (n, ok) in sorted(word_stats.items(), key=lambda kv: -kv[1][0]):
        if n >= 10:
            print(f"  {w}: {ok}/{n} = {100*ok/n:.1f}%")

    print("\nTop Wu-char confusions (ref -> hyp):")
    for (a, b), n in err_pairs.most_common(25):
        print(f"  {a} -> {b}: {n}")

if __name__ == "__main__":
    main()
