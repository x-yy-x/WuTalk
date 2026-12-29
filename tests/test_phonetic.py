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
    reading_metadata,
    reading_similarity,
    word_reading,
    word_reading_options,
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


# ----------------------------------------------------- coverage / metadata --
def test_curated_readings_metadata_and_coverage():
    import csv as _csv

    with open(LEX_DIR / "shanghai.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(_csv.DictReader(f))
    assert rows and {"reading_source", "reading_confidence"} <= set(rows[0])
    # Every lexicon entry now has a reading plus provenance metadata.
    assert all(row["reading"].strip() for row in rows)
    assert all(row["reading_source"].strip() for row in rows)
    assert all(row["reading_confidence"].strip() for row in rows)
    by_term = {row["term"]: row for row in rows}

    # Curated cultural/food readings are real readings, not literal Mandarin.
    assert word_reading("嘎讪胡") == ["ka", "sae", "wu"]
    assert word_reading("爷叔") == ["ya", "soh"]
    assert word_reading("扎台型") == ["tsaq", "de", "yin"]
    assert word_reading("拎勿清") == ["lin", "veh", "tshin"]
    assert word_reading("粢饭糕") == ["tshy", "vae", "kau"]
    assert word_reading("酒酿圆子") == ["tsieu", "gnian", "yoe", "tsy"]
    assert reading_metadata("嘎讪胡") == {
        "reading": "ka sae wu",
        "reading_source": "wuu_dict_normalized",
        "reading_confidence": "medium",
    }
    assert reading_metadata("爷叔")["reading_source"] == "verbavia"
    assert reading_metadata("爷叔")["reading_confidence"] == "high"
    assert by_term["豇豆"]["reading_source"] in {"curated_legacy", "verbavia", "derived_char"}
    assert by_term["豇豆"]["reading"] == "kaon deu"

    # Character reading fallback now covers 亚/索 and other previously missing chars.
    assert word_reading("亚索") == ["ya", "soh"]
    assert word_reading("茄山河") == ["ga", "sae", "wu"]
    assert word_reading("上昼") == ["zaon", "tseu"]
    # Polyphone options expose all plausible readings, not only the top one.
    le_options = word_reading_options("乐")
    assert ["loh"] in le_options and ["yah"] in le_options
    assert word_reading_options("") == []


def test_phonetic_recall_curated_and_multireading_surfaces():
    # 嘉山河 is the observed ASR output for 嘎讪胡 (TTS round-trip).
    cands = phonetic_candidates("阿拉坐下来嘉山河")
    assert cands[0]["from"] == "嘉山河" and cands[0]["to"] == "嘎讪胡"
    assert cands[0]["similarity"] == 1.0
    assert cands[0]["confidence"] == "high"
    assert cands[0]["to_reading"] == "ka sae wu"
    assert cands[0]["from_reading"] == "ka sae wu"
    assert cands[0]["reading_source"] == "wuu_dict_normalized"

    res = analyze_corrections("阿拉坐下来嘉山河")
    assert res["corrected_text"] == "阿拉坐下来嘎讪胡"
    assert res["auto_corrected"] is True

    cands = phonetic_candidates("亚索，侬好")
    assert cands[0]["from"] == "亚索" and cands[0]["to"] == "爷叔"
    assert cands[0]["confidence"] == "high"
    assert analyze_corrections("亚索，侬好")["corrected_text"] == "爷叔，侬好"

    # 茄山河 (another common spelling) is still recalled via near reading ga≈ka.
    cands = phonetic_candidates("坐下来茄山河")
    hit = next(c for c in cands if c["from"] == "茄山河" and c["to"] == "嘎讪胡")
    assert hit["similarity"] >= 0.85

    # Canonical 嘎讪胡 is never rewritten.
    assert analyze_corrections("阿拉坐下来嘎讪胡")["corrected_text"] == "阿拉坐下来嘎讪胡"


def test_evidence_terms_carry_reading_source():
    from app.backend.evidence_gate import rule_dialect_terms

    terms = rule_dialect_terms([], [{
        "from": "嘉山河", "to": "嘎讪胡", "reason": "phonetic_lexicon",
        "applied": True, "evidence": ["phonetic:嘉山河≈嘎讪胡"],
    }])
    assert terms and terms[0]["canonical"] == "嘎讪胡"
    assert terms[0]["reading"] == "ka sae wu"
    assert terms[0]["reading_source"] == "wuu_dict_normalized"
    assert terms[0]["reading_confidence"] == "medium"


def test_acoustic_hints_adjust_phonetic_candidates():
    # Without acoustics 客乐→克勒 is a medium (unapplied) recall.
    base = analyze_corrections("伊穿了客乐个")
    ke = next(c for c in base["corrections"] if c["from"] == "客乐" and c["to"] == "克勒")
    assert ke["confidence"] == "medium" and ke["applied"] is False

    # CTC acoustic support promotes it to an auto-applied high-confidence fix.
    hint = {"from": "客乐", "to": "克勒", "start": 3, "end": 5,
            "acoustic_delta": 0.06, "acoustic_support": "support"}
    supported = analyze_corrections("伊穿了客乐个", acoustic_hints=[hint])
    assert supported["corrected_text"] == "伊穿了克勒个"
    k2 = next(c for c in supported["corrections"] if c["from"] == "客乐" and c["to"] == "克勒")
    assert k2["confidence"] == "high" and k2["applied"] is True
    assert k2["acoustic_support"] == "support"
    assert "asr:acoustic_support" in k2["evidence"]

    # Negative acoustic delta is diagnostic only and must not veto a strong
    # reading/lexicon correction: the CTC model itself is biased toward its
    # surface output (observed 解山河/嘉山河 for 嘎讪胡 on real TTS audio).
    against = {"from": "嘉山河", "to": "嘎讪胡", "start": 5, "end": 8,
               "acoustic_delta": -0.36, "acoustic_support": "against"}
    kept = analyze_corrections("阿拉坐下来嘉山河", acoustic_hints=[against])
    assert kept["corrected_text"] == "阿拉坐下来嘎讪胡"
    c = next(c for c in kept["corrections"] if c["from"] == "嘉山河")
    assert c["confidence"] == "high" and c["applied"] is True
    assert c["acoustic_support"] == "against" and c["acoustic_delta"] == -0.36
    assert "asr:acoustic_against" not in c["evidence"]


def test_does_not_rewrite_window_containing_canonical_term():
    # Regression: new cultural term 油墩子 used to rewrite "有生煎" (contains canonical 生煎).
    text = "有生煎馒头、葱油饼，还有油墩子。"
    assert analyze_corrections(text)["corrected_text"] == text
    # A canonical term inside a larger correct phrase is left untouched.
    assert analyze_corrections("生煎馒头老好吃")["corrected_text"] == "生煎馒头老好吃"


def test_no_false_rewrites_for_suffix_or_existing_target():
    text = "侬晓得伐，昨日作业又没交，上课还开小差，我讲了多少趟了？"
    res = analyze_corrections(text)
    assert res["corrected_text"] == text
    assert not res["auto_corrected"]
    # 得伐 is a substring of canonical 晓得伐; 作业 must not become 昨日 which already appears.
    assert all(not c.get("applied") for c in res["corrections"])


def test_context_homophone_youhao_to_nonghao_only_in_action_context():
    for text in (
        "做事体勿要淘浆糊，花头勿要太多，侬好再坐下来嘎讪胡。",
        "做事体勿要淘浆糊，花头勿要太多，侬好侪坐下来嘎讪胡。",
    ):
        res = analyze_corrections(text)
        assert "弄好" in res["corrected_text"] and "侬好" not in res["corrected_text"]
        c = next(x for x in res["corrections"] if x["from"] == "侬好")
        assert c["to"] == "弄好" and c["reason"] == "context_homophone" and c["applied"] is True
    # Greetings must remain greetings.
    for text in ("侬好，今朝天气老好额。", "侬好伐？", "侬好！"):
        assert analyze_corrections(text)["corrected_text"] == text


def test_history_does_not_promote_weak_phonetic_false_positive():
    res = analyze_corrections("侬好，今朝天气老好额。", history=["有眼事体还没清爽"])
    assert res["corrected_text"] == "侬好，今朝天气老好额。"
    assert not any(c.get("applied") for c in res["corrections"])
