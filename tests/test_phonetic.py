# -*- coding: utf-8 -*-
"""Tests for the pronunciation-based candidate retrieval layer (phonetic.py)."""
from __future__ import annotations

import csv
import json
import pathlib

from app.backend.correction import analyze_corrections
from app.backend.phonetic import (
    corpus_plausibility,
    phonetic_candidates,
    reading_similarity,
    word_reading,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]
LEX_DIR = ROOT / "data" / "lexicon"


# --------------------------------------------------------------- resources --
def test_resources_exist_and_readings_loading():
    # Downloaded open data + derived phonetic resources are present and offline.
    assert (LEX_DIR / "verbavia" / "lexicon" / "course_lexicon.tsv").exists()
    assert (LEX_DIR / "verbavia" / "output" / "shanghainese_word_frequency.tsv").exists()
    assert (LEX_DIR / "wordfreq_readings.tsv").exists()
    assert (LEX_DIR / "corpus_ngram.json").exists()

    with open(LEX_DIR / "char_readings.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows and set(rows[0]) == {"char", "reading", "count"}
    by_char: dict[str, dict[str, int]] = {}
    for row in rows:
        by_char.setdefault(row["char"], {})[row["reading"]] = int(row["count"])
    # Polyphonic characters keep multiple readings with counts.
    assert {"loh", "yah"} <= set(by_char["乐"])
    assert all(v > 0 for v in by_char["乐"].values())
    # Curated character readings allow 孛相 / 母头 to be read offline.
    assert "beh" in by_char["孛"]
    assert "bah" in by_char["白"]
    assert "mu" in by_char["母"]

    # Canonical readings from lexicon / Verbavia.
    assert word_reading("白相") == ["bah", "sian"]
    assert word_reading("克勒") == ["kheh", "leh"]
    assert word_reading("老克勒") == ["lau", "kheh", "leh"]
    assert word_reading("豇豆") == ["kaon", "deu"]
    assert word_reading("馒头") == ["meu", "deu"]

    # Character-reading fallback (surface forms not in the canonical lexicon).
    assert word_reading("客乐") == ["khah", "loh"]
    assert word_reading("孛相") == ["beh", "sian"]
    assert word_reading("缸头") == ["kaon", "deu"]
    assert word_reading("母头") == ["mu", "deu"]
    assert word_reading("龘靐") is None
    assert word_reading("") is None

    # No variant mapping was added: these typo surfaces stay out of shanghai.csv.
    with open(LEX_DIR / "shanghai.csv", encoding="utf-8-sig", newline="") as f:
        terms = {row["term"] for row in csv.DictReader(f)}
    assert {"白相", "克勒", "老克勒", "豇豆", "馒头"} <= terms
    assert not ({"客乐", "孛相", "缸头", "母头"} & terms)

    # Corpus ngram resource has unigram + bigram counts.
    ngram = json.loads((LEX_DIR / "corpus_ngram.json").read_text(encoding="utf-8"))
    assert ngram["total_chars"] > 100000
    assert ngram["unigrams"].get("相", 0) > 0
    assert ngram["bigrams"].get("孛相", 0) > 0


# -------------------------------------------------------------- similarity --
def test_reading_similarity_basic_properties():
    assert reading_similarity(["bah", "sian"], ["bah", "sian"]) == 1.0
    assert reading_similarity("bah sian", ["bah", "sian"]) == 1.0
    assert reading_similarity(["non2"], ["non"]) == 1.0  # tolerate tone digits
    assert reading_similarity(["bah"], ["ba"]) > 0.9      # tolerate coda -h
    assert reading_similarity([], ["bah"]) == 0.0
    assert reading_similarity(word_reading("缸头"), word_reading("豇豆")) == 1.0
    assert reading_similarity(["kaon", "deu"], ["cin", "thie"]) < 0.6
    for val in (
        reading_similarity(["beh", "sian"], ["bah", "sian"]),
        reading_similarity(["khah", "loh"], ["kheh", "leh"]),
        reading_similarity(["mu", "deu"], ["meu", "deu"]),
    ):
        assert 0.0 <= val <= 1.0


def test_reading_similarity_target_pairs():
    pairs = [
        ("孛相", "白相", 0.90),
        ("客乐", "克勒", 0.85),
        ("老客乐", "老克勒", 0.90),
        ("缸头", "豇豆", 1.0),
        ("母头", "馒头", 0.80),
    ]
    for a, b, low in pairs:
        ra, rb = word_reading(a), word_reading(b)
        assert ra and rb
        sim = reading_similarity(ra, rb)
        assert low <= sim <= 1.0
        assert abs(sim - reading_similarity(rb, ra)) < 1e-9


def test_corpus_plausibility():
    for surface in ("搿个", "阿拉", "孛相", "白相", "馒头"):
        val = corpus_plausibility(surface)
        assert 0.0 <= val <= 1.0
    assert corpus_plausibility("") == 0.0
    assert corpus_plausibility("搿个") > corpus_plausibility("龘靐")
    assert corpus_plausibility("孛相") > corpus_plausibility("龘靐")


# ---------------------------------------------------- candidate retrieval --
def test_phonetic_candidates_recall_targets():
    text = "伊穿了老客乐个"
    cands = phonetic_candidates(text)
    pairs = {(c["from"], c["to"]) for c in cands}
    assert ("老客乐", "老克勒") in pairs
    assert ("客乐", "克勒") in pairs

    cands = phonetic_candidates("伊穿了客乐个")
    assert any(c["from"] == "客乐" and c["to"] == "克勒" for c in cands)

    cands = phonetic_candidates("阿拉去孛相")
    top = cands[0]
    assert top["from"] == "孛相" and top["to"] == "白相"
    assert top["similarity"] >= 0.90
    assert top["score"] >= 0.80 and top["confidence"] == "high"
    assert top["reason"] == "phonetic_lexicon"
    assert top["evidence"] == ["phonetic:孛相≈白相", "lexicon:白相"]
    assert (top["start"], top["end"]) == (3, 5)

    cands = phonetic_candidates("今朝还有缸头炒肉伐？")
    assert cands[0]["from"] == "缸头" and cands[0]["to"] == "豇豆"
    assert cands[0]["similarity"] == 1.0 and cands[0]["confidence"] == "high"

    cands = phonetic_candidates("生煎母头")
    mu = next(c for c in cands if c["from"] == "母头" and c["to"] == "馒头")
    assert mu["similarity"] >= 0.80


def test_candidate_contract_determinism_and_history_bonus():
    text = "伊穿了老客乐个"
    out1 = phonetic_candidates(text, top_k=3)
    out2 = phonetic_candidates(text, top_k=3)
    assert out1 == out2
    assert 0 < len(out1) <= 3
    assert len({(c["from"], c["to"], c["start"], c["end"]) for c in out1}) == len(out1)
    for c in out1:
        assert text[c["start"]:c["end"]] == c["from"]
        assert c["to"] != c["from"]
        assert 0.0 <= c["similarity"] <= 1.0
        assert 0.0 <= c["score"] <= 1.0
        assert c["reason"] == "phonetic_lexicon"
        assert c["confidence"] in {"high", "medium"}
        assert c["evidence"][0] == f"phonetic:{c['from']}≈{c['to']}"
        assert c["evidence"][1] == f"lexicon:{c['to']}"

    base = next(c for c in phonetic_candidates("阿拉去孛相") if c["to"] == "白相")
    boosted = next(
        c for c in phonetic_candidates("阿拉去孛相", history=["伊欢喜白相"])
        if c["to"] == "白相"
    )
    assert boosted["score"] > base["score"]

    # Correct canonical text is left alone (no candidate, no rewrite).
    assert phonetic_candidates("阿拉去白相") == []
    assert analyze_corrections("阿拉去白相")["corrected_text"] == "阿拉去白相"


# ---------------------------------------------------------- integration ----
def test_correction_integration_candidates_and_auto_apply():
    res = analyze_corrections("伊穿了老客乐个")
    assert res["original_text"] == "伊穿了老客乐个"
    # Phonetic candidate recalled and, being high-confidence, auto-applied.
    assert any(c["to"] in {"克勒", "老克勒"} for c in res["corrections"])
    corr = next(c for c in res["corrections"] if c["to"] in {"克勒", "老克勒"})
    assert corr["reason"] == "phonetic_lexicon"
    assert corr["score"] >= 0.80 and corr["confidence"] == "high"
    assert corr["applied"] is True
    assert res["corrected_text"] == "伊穿了老克勒个"
    assert res["auto_corrected"] is True

    # A strong but medium-confidence recall (客乐≈克勒) is surfaced for
    # confirmation without being auto-applied.
    res = analyze_corrections("伊穿了客乐个")
    assert res["corrected_text"] == "伊穿了客乐个"
    assert res["auto_corrected"] is False
    ke = next(c for c in res["corrections"] if c["from"] == "客乐" and c["to"] == "克勒")
    assert ke["reason"] == "phonetic_lexicon"
    assert ke["confidence"] == "medium" and ke["applied"] is False

    res = analyze_corrections("阿拉去孛相")
    assert res["corrected_text"] == "阿拉去白相"
    assert res["auto_corrected"] is True
    corr = next(c for c in res["corrections"] if c["from"] == "孛相" and c["to"] == "白相")
    assert corr["applied"] is True
    assert corr["reason"] == "phonetic_lexicon"
    assert corr["confidence"] == "high"
    assert "phonetic:孛相≈白相" in corr["evidence"]
    assert "lexicon:白相" in corr["evidence"]
    assert "孛相" in res["applied_from_terms"]


def test_correction_integration_keeps_rules_and_hotwords_first():
    res = analyze_corrections("阿姨，今朝还有缸头炒肉伐？")
    assert res["corrected_text"] == "阿姨，今朝还有豇豆炒肉伐？"
    assert res["corrections"][0]["from"] == "缸头炒肉"
    assert res["corrections"][0]["reason"] == "homophone_food"
    assert res["corrections"][0]["applied"] is True

    res = analyze_corrections("今朝有红烧内伐？", hotwords=[{"from": "红烧内", "to": "红烧肉"}])
    assert res["corrected_text"] == "今朝有红烧肉伐？"
    assert res["corrections"][0]["reason"] == "personal_feedback"


def test_no_false_high_confidence_on_normal_mandarin():
    samples = [
        "今天天气很好，我们去公园散步。",
        "请帮我看看这个菜单的价格。",
        "我想买一杯咖啡和一个三明治。",
        "明天上午九点开会，请大家准时参加。",
        "请问去火车站怎么走？大概需要多长时间？",
        "这个菜有点咸，能不能少放一点盐？",
    ]
    for text in samples:
        assert all(c["confidence"] != "high" for c in phonetic_candidates(text)), text
        res = analyze_corrections(text)
        assert res["auto_corrected"] is False, text
        assert res["corrected_text"] == text
        assert all(c["confidence"] != "high" for c in res["corrections"]), text
        assert all(c["applied"] is False for c in res["corrections"]), text
