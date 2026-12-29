# -*- coding: utf-8 -*-
"""Pronunciation-based candidate retrieval for Shanghainese ASR correction.

This module is a purely data-driven phonetic recall layer.  It never maps a
surface variant to a canonical word directly; instead it compares the Wu
reading of a sliding character window against the readings of all canonical
lexicon terms and returns the best phonetic matches.

Resources (all offline, stdlib only, lazy-loaded and cached):
  data/lexicon/shanghai.csv          canonical terms + readings (some curated)
  data/lexicon/char_readings.csv     char -> Wu reading, with counts
  data/lexicon/wordfreq_readings.tsv Verbavia word frequency / readings (CC0)
  data/lexicon/corpus_ngram.json     char unigram/bigram counts from the
                                     4851 Shanghainese ASR transcript labels

Public API:
  word_reading(term)                    -> list[str] | None
  word_reading_options(term)            -> list[list[str]]
  reading_metadata(term)                -> dict  (source / confidence)
  reading_similarity(a_readings, b_readings) -> float in [0, 1]
  corpus_plausibility(surface)          -> float in [0, 1]
  phonetic_candidates(text, top_k=5, history=None) -> list[dict]
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
from collections import defaultdict
from functools import lru_cache
from typing import Any, Sequence

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LEXICON_DIR = os.path.join(ROOT, "data", "lexicon")
LEXICON_PATH = os.path.join(LEXICON_DIR, "shanghai.csv")
CHAR_READINGS_PATH = os.path.join(LEXICON_DIR, "char_readings.csv")
WORD_FREQ_PATH = os.path.join(LEXICON_DIR, "wordfreq_readings.tsv")
CORPUS_NGRAM_PATH = os.path.join(LEXICON_DIR, "corpus_ngram.json")

MIN_SIMILARITY = 0.70
AUTO_CONFIDENCE = 0.80

# Sliding-window lengths: focus on 2..4 characters to avoid single-char noise.
_WINDOW_LENGTHS = (2, 3, 4)
_CJK_RE = re.compile(r"^[\u4e00-\u9fff]+$")

# Wu Association romanisation initials (longest first) + optional rime.
# e.g. "khah" -> ("kh", "ah"), "sian" -> ("s", "ian"), "'m" -> ("m", "").
_INITIAL_RE = re.compile(
    r"^(tsh|ts|ch|sh|kh|gh|ng|ny|th|ph|zh|jh|[bpmfvdtnlszcjkgqhrwxy])?"
)
_INITIAL_GROUPS = {
    "b": "labial_stop", "p": "labial_stop", "ph": "labial_stop",
    "d": "alveolar_stop", "t": "alveolar_stop", "th": "alveolar_stop",
    "g": "velar_stop", "k": "velar_stop", "kh": "velar_stop",
    "z": "affricate", "ts": "affricate", "tsh": "affricate",
    "j": "palatal", "c": "palatal", "ch": "palatal",
    "s": "alveolar_fric", "sh": "alveolar_fric",
    "v": "labial_fric", "f": "labial_fric",
    "w": "glide", "y": "glide",
}


# ----------------------------------------------------------------- loading --
@lru_cache(maxsize=1)
def _load_lexicon() -> dict[str, dict[str, Any]]:
    """term -> {"reading", "reading_source", "reading_confidence"} for canonical lexicon."""
    out: dict[str, dict[str, Any]] = {}
    if not os.path.exists(LEXICON_PATH):
        return out
    with open(LEXICON_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            term = (row.get("term") or "").strip()
            if not term:
                continue
            out[term] = {
                "reading": (row.get("reading") or "").strip(),
                "reading_source": (row.get("reading_source") or "").strip(),
                "reading_confidence": (row.get("reading_confidence") or "").strip(),
            }
    return out


@lru_cache(maxsize=1)
def _load_char_readings() -> dict[str, tuple[tuple[str, int], ...]]:
    """char -> ((reading, count), ...) sorted by count descending."""
    tmp: dict[str, list[tuple[str, int]]] = defaultdict(list)
    if not os.path.exists(CHAR_READINGS_PATH):
        return {}
    with open(CHAR_READINGS_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            ch = (row.get("char") or "").strip()
            rd = (row.get("reading") or "").strip()
            if not ch or not rd:
                continue
            try:
                count = int(float(row.get("count") or 0))
            except (TypeError, ValueError):
                count = 0
            tmp[ch].append((rd, count))
    out: dict[str, tuple[tuple[str, int], ...]] = {}
    for ch, vals in tmp.items():
        vals.sort(key=lambda x: (-x[1], x[0]))
        out[ch] = tuple(vals)
    return out


@lru_cache(maxsize=1)
def _load_word_freq() -> dict[str, float]:
    """word -> frequency prior in [0, 1] from Verbavia combined_per_million."""
    out: dict[str, float] = {}
    if not os.path.exists(WORD_FREQ_PATH):
        return out
    cpm: dict[str, float] = {}
    with open(WORD_FREQ_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            word = (row.get("word") or "").strip()
            if not word:
                continue
            try:
                val = float(row.get("combined_per_million") or 0)
            except (TypeError, ValueError):
                val = 0.0
            if val > 0:
                cpm[word] = val
    if not cpm:
        return out
    top = max(cpm.values())
    denom = math.log1p(top)
    if denom <= 0:
        return out
    for word, val in cpm.items():
        out[word] = min(1.0, max(0.0, math.log1p(val) / denom))
    return out


@lru_cache(maxsize=1)
def _load_corpus_ngram() -> dict[str, Any]:
    """Load compact char unigram/bigram counts (empty model if unavailable)."""
    model: dict[str, Any] = {
        "total_chars": 0, "total_bigrams": 0,
        "unigrams": {}, "bigrams": {}, "vocab": 0,
    }
    if not os.path.exists(CORPUS_NGRAM_PATH):
        return model
    try:
        with open(CORPUS_NGRAM_PATH, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return model
    if not isinstance(raw, dict):
        return model
    unigrams = raw.get("unigrams") or {}
    bigrams = raw.get("bigrams") or {}
    model["unigrams"] = {str(k): int(v) for k, v in unigrams.items()}
    model["bigrams"] = {str(k): int(v) for k, v in bigrams.items()}
    model["total_chars"] = int(raw.get("total_chars") or sum(model["unigrams"].values()))
    model["total_bigrams"] = int(raw.get("total_bigrams") or sum(model["bigrams"].values()))
    model["vocab"] = max(1, len(model["unigrams"]))
    return model


_MAX_CHAR_ALTERNATIVES = 3
_MAX_READING_COMBINATIONS = 12


def _char_reading_combinations(term: str) -> tuple[tuple[str, ...], ...]:
    """Cartesian product of the top char readings (bounded, primary first)."""
    char_readings = _load_char_readings()
    combos: list[tuple[str, ...]] = [()]
    for ch in term:
        options = char_readings.get(ch)
        if not options:
            return ()
        alternatives = [rd for rd, _ in options[:_MAX_CHAR_ALTERNATIVES]]
        combos = [prefix + (rd,) for prefix in combos for rd in alternatives]
        if len(combos) > _MAX_READING_COMBINATIONS:
            combos = combos[:_MAX_READING_COMBINATIONS]
    return tuple(combos)


@lru_cache(maxsize=4096)
def _word_reading_options_cached(term: str) -> tuple[tuple[str, ...], ...]:
    """All plausible readings for ``term``: canonical reading first, then
    bounded polyphone character combinations (deduplicated, order stable)."""
    options: list[tuple[str, ...]] = []
    info = _load_lexicon().get(term)
    if info and info["reading"]:
        syllables = tuple(info["reading"].split())
        if len(syllables) == len(term):
            options.append(syllables)
    for combo in _char_reading_combinations(term):
        if combo not in options:
            options.append(combo)
    return tuple(options)


@lru_cache(maxsize=4096)
def _term_reading_options_cached(term: str) -> tuple[tuple[str, ...], ...]:
    """Readings used when a term is a *target* canonical entry.

    If the lexicon has an aligned curated reading, trust it alone; otherwise
    use the polyphone character combinations.
    """
    info = _load_lexicon().get(term)
    if info and info["reading"]:
        syllables = tuple(info["reading"].split())
        if len(syllables) == len(term):
            return (syllables,)
    return _char_reading_combinations(term)


@lru_cache(maxsize=1)
def _lexicon_index() -> tuple[dict[str, tuple[tuple[str, ...], ...]], dict[int, tuple[tuple[str, tuple[tuple[str, ...], ...]], ...]], frozenset[str]]:
    """Pre-compute canonical term reading options, grouped by term length."""
    lex = _load_lexicon()
    readings: dict[str, tuple[tuple[str, ...], ...]] = {}
    for term in lex:
        opts = _term_reading_options_cached(term)
        if opts:
            readings[term] = opts
    by_len_lists: dict[int, list[tuple[str, tuple[tuple[str, ...], ...]]]] = defaultdict(list)
    for term, opts in readings.items():
        by_len_lists[len(term)].append((term, opts))
    by_len = {n: tuple(vals) for n, vals in by_len_lists.items()}
    return readings, by_len, frozenset(lex)


# ------------------------------------------------------------ readings API --
def word_reading(term: str) -> list[str] | None:
    """Return the primary Wu reading syllables of ``term``, or None if unknown.

    Uses the canonical lexicon reading when present (and aligned to the
    characters); otherwise falls back to the highest-count character reading
    for each character in ``term``.  Alternative polyphone readings are
    available through :func:`word_reading_options`.
    """
    term = (term or "").strip()
    if not term:
        return None
    options = _word_reading_options_cached(term)
    return list(options[0]) if options else None


def word_reading_options(term: str) -> list[list[str]]:
    """Return all plausible Wu reading variants for ``term`` (canonical first)."""
    term = (term or "").strip()
    if not term:
        return []
    return [list(opt) for opt in _word_reading_options_cached(term)]


def clear_lexicon_caches() -> None:
    """Clear caches that depend on shanghai.csv after a lexicon edit."""
    for fn in (_load_lexicon, _lexicon_index, _word_reading_options_cached,
               _term_reading_options_cached, _term_prior):
        try:
            fn.cache_clear()
        except AttributeError:
            pass


def reading_metadata(term: str) -> dict[str, str]:
    """Return reading provenance (``reading``, ``reading_source``,
    ``reading_confidence``) for a lexicon term; empty strings if absent."""
    info = _load_lexicon().get((term or "").strip()) or {}
    return {
        "reading": str(info.get("reading") or ""),
        "reading_source": str(info.get("reading_source") or ""),
        "reading_confidence": str(info.get("reading_confidence") or ""),
    }


# --------------------------------------------------------- similarity core --
def _as_syllables(value: Sequence[str] | str) -> list[str]:
    if isinstance(value, str):
        return value.split()
    return [str(v) for v in value]


def _normalize_syllable(syllable: str) -> str:
    s = (syllable or "").strip().lower()
    if s.startswith("'"):
        s = s[1:]
    # tolerate tone numbers if a source ever includes them (e.g. "non2")
    s = re.sub(r"\d+$", "", s)
    return s


def _split_syllable(syllable: str) -> tuple[str, str]:
    match = _INITIAL_RE.match(syllable)
    initial = match.group(1) or "" if match else ""
    return initial, syllable[len(initial):]


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost))
        prev = cur
    return prev[-1]


def _initial_similarity(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    if _INITIAL_GROUPS.get(a) and _INITIAL_GROUPS.get(a) == _INITIAL_GROUPS.get(b):
        return 0.5
    return 0.0


def _vowel_similarity(a: str, b: str, checked: bool) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.2
    if checked and len(a) == 1 and len(b) == 1:
        # Wu checked-tone (入声) vowels are short and romanised inconsistently
        # across sources/ASR (ah/eh/oh/ih/uh); treat them as close variants.
        return 0.75
    dist = _levenshtein(a, b)
    return max(0.0, 1.0 - dist / float(max(len(a), len(b)))) * 0.6


@lru_cache(maxsize=16384)
def _syllable_similarity(a: str, b: str) -> float:
    a = _normalize_syllable(a)
    b = _normalize_syllable(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ini_a, fin_a = _split_syllable(a)
    ini_b, fin_b = _split_syllable(b)
    coda_a, coda_b = fin_a.endswith("h"), fin_b.endswith("h")
    vowel_a = fin_a[:-1] if coda_a else fin_a
    vowel_b = fin_b[:-1] if coda_b else fin_b
    ini_sim = _initial_similarity(ini_a, ini_b)
    vowel_sim = _vowel_similarity(vowel_a, vowel_b, coda_a and coda_b)
    coda_sim = 1.0 if coda_a == coda_b else 0.75
    fin_sim = 0.65 * vowel_sim + 0.35 * coda_sim
    return 0.5 * ini_sim + 0.5 * fin_sim


@lru_cache(maxsize=32768)
def _reading_similarity_cached(a: tuple[str, ...], b: tuple[str, ...]) -> float:
    if not a or not b:
        return 0.0
    na, nb = len(a), len(b)
    if na == nb and all(_normalize_syllable(x) == _normalize_syllable(y) for x, y in zip(a, b)):
        return 1.0

    prev = [0.0] * (nb + 1)
    for i in range(1, na + 1):
        cur = [0.0] * (nb + 1)
        ai = a[i - 1]
        for j in range(1, nb + 1):
            sub = prev[j - 1] + _syllable_similarity(ai, b[j - 1])
            cur[j] = max(prev[j], cur[j - 1], sub)
        prev = cur
    score = prev[nb] / float(max(na, nb))
    return max(0.0, min(1.0, score))


def reading_similarity(
    a_readings: Sequence[str] | str,
    b_readings: Sequence[str] | str,
) -> float:
    """Normalized weighted syllable similarity between two readings, in [0, 1].

    Uses a Needleman-Wunsch alignment over syllables (substitution = weighted
    initial/final similarity, gap = 0), normalized by the longer reading
    length.  Identical readings return 1.0; tone/coda (``-h``) and checked
    vowel spelling quirks are tolerated.
    """
    a = tuple(_as_syllables(a_readings))
    b = tuple(_as_syllables(b_readings))
    if not a or not b:
        return 0.0
    return _reading_similarity_cached(a, b)


# ------------------------------------------------------------ corpus prior --
def corpus_plausibility(surface: str) -> float:
    """Smoothed char/bigram likelihood of ``surface`` in the 4851-label corpus.

    Returns a 0..1 score (logistic squash of mean log-probability, with
    unigram back-off for unseen bigrams).  Unknown/rare strings score low;
    frequent, corpus-attested strings score high.
    """
    surface = (surface or "").strip()
    chars = [c for c in surface if not c.isspace()]
    if not chars:
        return 0.0
    model = _load_corpus_ngram()
    total = model["total_chars"]
    if total <= 0:
        return 0.0
    unigrams: dict[str, int] = model["unigrams"]
    bigrams: dict[str, int] = model["bigrams"]
    vocab = model["vocab"]
    alpha = 5.0
    uni_denom = total + 0.5 * (vocab + 1)

    def unigram_prob(ch: str) -> float:
        return (unigrams.get(ch, 0) + 0.5) / uni_denom

    logps: list[float] = [math.log(unigram_prob(c)) for c in chars]
    for i in range(len(chars) - 1):
        first, second = chars[i], chars[i + 1]
        p_uni = unigram_prob(second)
        p_bi = (bigrams.get(first + second, 0) + alpha * p_uni) / (unigrams.get(first, 0) + alpha)
        logps.append(math.log(max(p_bi, 1e-12)))
    mean_lp = sum(logps) / len(logps)
    # Calibrated against the transcript corpus: ~-4 => frequent, ~-12 => unseen.
    val = 1.0 / (1.0 + math.exp(-(mean_lp + 8.5) / 2.0))
    return round(max(0.0, min(1.0, val)), 4)


@lru_cache(maxsize=4096)
def _term_prior(term: str) -> float:
    """Lexicon/corpus prior: canonical membership + frequency + plausibility."""
    freq = _load_word_freq().get(term, 0.0)
    plaus = corpus_plausibility(term)
    # Every term considered here is a canonical lexicon entry (0.93 anchor);
    # the remaining weight prefers common, corpus-attested words.
    return max(0.0, min(1.0, 0.93 + 0.035 * freq + 0.035 * plaus))


# ------------------------------------------------------- candidate recall --
def phonetic_candidates(
    text: str,
    top_k: int = 5,
    history: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Return phonetic correction candidates for sliding character windows.

    For each 2..4 char window of ``text`` (skipping windows that are already
    canonical terms or contain non-CJK characters), compare every plausible
    Wu reading of the window (polyphone character combinations, bounded) with
    every canonical lexicon term of the same length.  Keep matches with best
    reading similarity >= 0.70 and score them as::

        score = 0.65 * similarity + 0.20 * prior
                + 0.15 * (canonical term already appears in text/history)

    Results are deterministically sorted by score, similarity, position.
    """
    text = text or ""
    if not text:
        return []
    readings_by_term, by_len, lex_terms = _lexicon_index()
    if not readings_by_term:
        return []
    history_text = " ".join(str(h) for h in (history or []) if isinstance(h, str))

    best: dict[tuple[int, int, str], dict[str, Any]] = {}
    n = len(text)
    for length in _WINDOW_LENGTHS:
        pool = by_len.get(length)
        if not pool:
            continue
        for start in range(0, n - length + 1):
            span = text[start:start + length]
            if not _CJK_RE.match(span):
                continue
            if span in lex_terms:
                # Already a canonical term; do not rewrite correct text.
                continue
            if any(term in span for term in lex_terms if len(term) >= 2):
                # Never rewrite a window that contains a canonical multi-char
                # term (e.g. 有生煎 should not become 油墩子).
                continue
            if any(span != term and span in term for term in lex_terms if len(term) > len(span)):
                # Never rewrite a proper substring of a canonical term
                # (e.g. 得伐 inside 晓得伐 must not become 对伐).
                continue
            a_options = _word_reading_options_cached(span)
            if not a_options:
                continue
            end = start + length
            for term, b_options in pool:
                if term == span or term in text:
                    # Do not turn a different window into a canonical word that
                    # already appears in the current text (avoids 作业→昨日 duplicates).
                    continue
                sim = 0.0
                best_a, best_b = a_options[0], b_options[0]
                for a_reading in a_options:
                    for b_reading in b_options:
                        s = _reading_similarity_cached(a_reading, b_reading)
                        if s > sim:
                            sim, best_a, best_b = s, a_reading, b_reading
                if sim < MIN_SIMILARITY:
                    continue
                prior = _term_prior(term)
                # History bonus only applies to already-strong phonetic matches;
                # otherwise a common word in history (e.g. 事体) can drag in a
                # weak match (e.g. 朝天→事体) and cause a high-confidence false fix.
                appears = ((term in text) or (term in history_text)) and sim >= 0.85
                score = 0.65 * sim + 0.20 * prior + (0.15 if appears else 0.0)
                score = round(min(score, 0.99), 3)
                if score < 0.5:
                    continue
                key = (start, end, term)
                existing = best.get(key)
                if existing is not None and existing["score"] >= score:
                    continue
                sim_r = round(sim, 3)
                meta = reading_metadata(term)
                candidate = {
                    "from": span,
                    "to": term,
                    "start": start,
                    "end": end,
                    "similarity": sim_r,
                    "score": score,
                    "reason": "phonetic_lexicon",
                    "evidence": [f"phonetic:{span}≈{term}", f"lexicon:{term}"],
                    "confidence": "high" if score >= AUTO_CONFIDENCE else "medium",
                    "from_reading": " ".join(best_a),
                    "to_reading": " ".join(best_b),
                    "reading_source": meta.get("reading_source", ""),
                    "reading_confidence": meta.get("reading_confidence", ""),
                }
                best[key] = candidate

    ordered = sorted(
        best.values(),
        key=lambda c: (-c["score"], -c["similarity"], c["start"], c["end"], c["to"]),
    )
    return ordered[:max(0, int(top_k))]
