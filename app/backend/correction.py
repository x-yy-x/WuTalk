# -*- coding: utf-8 -*-
"""Context-aware ASR post-correction (candidate recall + rescoring).

Member A layer: does not retrain the ASR model. Uses
- a maintainable alias/homophone table (data/lexicon/corrections.csv),
- the scene vocabulary (data/scenarios/cards.json),
- recent dialogue history and ASR low-confidence spans,
- optional personal corrections from user feedback (hotwords),
to propose (and, when confidence is high, auto-apply) corrected spans.

The result is consumed by Member B (LLM understanding) and by the frontend:
  {
    "original_text": "...",
    "corrected_text": "...",     # original with auto-applied corrections
    "corrections": [{"from","to","start","end","reason","evidence","confidence","score","applied"}],
    "auto_corrected": bool
  }
"""
from __future__ import annotations

import csv
import json
import os
import re
from functools import lru_cache
from typing import Any

from .phonetic import phonetic_candidates

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA_DIR = os.path.join(ROOT, "data")
RULES_PATH = os.path.join(DATA_DIR, "lexicon", "corrections.csv")
CARDS_PATH = os.path.join(DATA_DIR, "scenarios", "cards.json")

AUTO_APPLY_THRESHOLD = 0.80
MIN_SCORE = 0.55


@lru_cache(maxsize=1)
def _load_rules() -> tuple[dict, ...]:
    if not os.path.exists(RULES_PATH):
        return ()
    rules = []
    with open(RULES_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            variants = [v.strip() for v in (row.get("variants") or "").split("|") if v.strip()]
            target = (row.get("target") or "").strip()
            if not variants or not target:
                continue
            rules.append({
                "variants": variants,
                "target": target,
                "reason": (row.get("reason") or "lexicon_correction").strip(),
                "scenes": [s.strip() for s in (row.get("scenes") or "").split("|") if s.strip()],
                "contexts": [c.strip() for c in (row.get("contexts") or "").split("|") if c.strip()],
                "base_confidence": float(row.get("base_confidence") or 0.8),
                "evidence": (row.get("evidence") or ("correction:" + target)).strip(),
            })
    return tuple(rules)


@lru_cache(maxsize=1)
def _scene_terms() -> dict[str, set[str]]:
    try:
        cards = json.load(open(CARDS_PATH, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, set[str]] = {}
    for scene, card in cards.items():
        terms = set(card.get("foods") or []) | set(card.get("materials") or [])
        out[scene] = {t for t in terms if isinstance(t, str) and t}
    return out


_CJK_SPACE_RE = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")
# “侬好” followed (possibly after 再/就/才/侪/都/了/以后/之后) by a verb/action
# phrase signals “弄好” (done/finished), not the greeting “你好”.
_CONTEXT_YOUHAO_RE = re.compile(
    r"侬好(?=(?:(?:再|就|才|侪|都|了|以后|之后)\s*)*"
    r"(?:坐下来|坐下|坐|做|弄|收作|整理|清爽|嘎讪胡|聊|去|来))"
)


def tidy_text(text: str) -> str:
    """Remove stray ASCII spaces left between Chinese characters after replacements."""
    return _CJK_SPACE_RE.sub("", text or "")


def _find_all(text: str, needle: str) -> list[tuple[int, int]]:
    spans, start = [], 0
    while needle:
        i = text.find(needle, start)
        if i < 0:
            break
        spans.append((i, i + len(needle)))
        start = i + 1
    return spans


def _overlaps(a: dict, b: dict) -> bool:
    return not (a["end"] <= b["start"] or a["start"] >= b["end"])


def analyze_corrections(
    text: str,
    history: list[str] | None = None,
    low_conf_spans: list[dict] | None = None,
    scene_hint: str | None = None,
    hotwords: list[dict] | None = None,
    acoustic_hints: list[dict] | None = None,
) -> dict[str, Any]:
    """Recall correction candidates, rescore with context, auto-apply high-confidence ones.

    ``acoustic_hints`` (optional) come from ASR CTC candidate re-scoring: each item
    has from/to/start/end plus acoustic_delta/acoustic_support ("support" /
    "against" / "neutral").  They only adjust phonetic candidates, never replace
    the lexicon/reading evidence.
    """
    text = text or ""
    history = [h for h in (history or []) if isinstance(h, str)]
    acoustic_by_key: dict[tuple, dict] = {}
    acoustic_by_pair: dict[tuple[str, str], dict] = {}
    for hint in acoustic_hints or []:
        if not isinstance(hint, dict):
            continue
        h_from = str(hint.get("from") or "")
        h_to = str(hint.get("to") or "")
        if not h_from or not h_to:
            continue
        key = (h_from, h_to, hint.get("start"), hint.get("end"))
        acoustic_by_key[key] = hint
        acoustic_by_pair.setdefault((h_from, h_to), hint)
    low_terms = []
    for s in low_conf_spans or []:
        if isinstance(s, dict) and s.get("term"):
            low_terms.append(str(s.get("term")))
    context_text = " ".join([text, *history])
    scene_terms = _scene_terms().get(scene_hint or "", set())

    candidates: list[dict[str, Any]] = []

    # 1) personal corrections learned from user feedback (highest priority)
    for hw in hotwords or []:
        if not isinstance(hw, dict):
            continue
        src = str(hw.get("from") or hw.get("before") or hw.get("term") or "").strip()
        dst = str(hw.get("to") or hw.get("after") or hw.get("target") or "").strip()
        if not src or not dst or src == dst or len(src) > 12 or len(dst) > 12:
            continue
        for start, end in _find_all(text, src):
            candidates.append({
                "from": src, "to": dst, "start": start, "end": end,
                "reason": "personal_feedback", "evidence": ["feedback:user"],
                "confidence": "high", "score": 0.97, "applied": False,
            })

    # 2) rule / alias / homophone table
    for rule in _load_rules():
        if rule["contexts"] and not any(c in context_text for c in rule["contexts"]):
            continue
        for variant in rule["variants"]:
            if variant == rule["target"]:
                continue
            for start, end in _find_all(text, variant):
                score = rule["base_confidence"]
                evidence = [rule["evidence"], "lexicon:" + rule["target"]]
                if scene_hint and scene_hint in rule["scenes"]:
                    score += 0.04
                if any(rule["target"] in t or t in rule["target"] for t in scene_terms):
                    score += 0.03
                if any(rule["target"] in h for h in history) or any(h and h in rule["target"] for h in history):
                    score += 0.03
                    evidence.append("context:history")
                span_text = text[start:end]
                if any(lt and (lt in span_text or span_text in lt) for lt in low_terms):
                    score += 0.04
                    evidence.append("asr:low_conf")
                score = round(min(score, 0.99), 2)
                if score < MIN_SCORE:
                    continue
                candidates.append({
                    "from": variant, "to": rule["target"], "start": start, "end": end,
                    "reason": rule["reason"], "evidence": list(dict.fromkeys(evidence)),
                    "confidence": "high" if score >= AUTO_APPLY_THRESHOLD else "medium",
                    "score": score, "applied": False,
                })

    # 2a2) context-dependent homophone disambiguation:
    # “侬好” is normally a greeting, but before an action/completion predicate
    # (e.g. 侬好再坐下来 / 侬好侪坐下来) it is usually the verb phrase “弄好”
    # (“finished / done”).  Keep greeting usages untouched.
    for match in _CONTEXT_YOUHAO_RE.finditer(text):
        candidates.append({
            "from": "侬好", "to": "弄好",
            "start": match.start(), "end": match.end(),
            "reason": "context_homophone",
            "evidence": ["context:侬好后接动作或完成语境", "lexicon:弄好"],
            "confidence": "high", "score": 0.88, "applied": False,
        })

    # 2b) phonetic recall from canonical readings (no variant mapping table).
    # Existing hotword/rule candidates keep priority: skip phonetic candidates
    # that overlap an existing candidate span (which also removes duplicates).
    existing_candidates = list(candidates)
    has_existing = bool(existing_candidates)
    for pc in phonetic_candidates(text, top_k=5, history=history):
        hint = acoustic_by_key.get(
            (pc.get("from"), pc.get("to"), pc.get("start"), pc.get("end"))
        ) or acoustic_by_pair.get((pc.get("from"), pc.get("to")))
        support = str(hint.get("acoustic_support") or "") if hint else ""
        high = pc.get("confidence") == "high"
        # Merge auto-applicable (high) recalls plus very strong medium recalls
        # (reading similarity >= 0.90) that stay unapplied for confirmation;
        # weaker medium guesses would turn ordinary sentences AMBIGUOUS.  An
        # acoustically supported medium recall (sim >= 0.85) may also enter.
        if not high and pc.get("similarity", 0.0) < 0.90:
            if not (support == "support" and pc.get("similarity", 0.0) >= 0.85):
                continue
        # Existing hotword/rule candidates keep priority over medium recalls;
        # overlap skipping covers duplicate spans as well.
        if has_existing and not high and support != "support":
            continue
        if any(_overlaps(pc, kept) for kept in existing_candidates):
            continue
        pc = dict(pc)
        pc["applied"] = False
        if hint:
            try:
                delta = float(hint.get("acoustic_delta") or 0.0)
            except (TypeError, ValueError):
                delta = 0.0
            pc["acoustic_delta"] = round(delta, 4)
            pc["acoustic_support"] = support or "neutral"
            evidence = list(pc.get("evidence") or [])
            if support == "support":
                pc["score"] = round(min(0.99, float(pc.get("score") or 0.0) + 0.06), 3)
                if pc["score"] >= AUTO_APPLY_THRESHOLD:
                    pc["confidence"] = "high"
                evidence.append("asr:acoustic_support")
            # Acoustic "against" is kept as diagnostic metadata only.  The same
            # CTC model tends to favour its own (possibly biased) surface chars
            # for rare canonical terms — e.g. 解山河/嘉山河 over 嘎讪胡 — so it
            # must never veto a reading/lexicon-backed correction.
            pc["evidence"] = list(dict.fromkeys(evidence))
        candidates.append(pc)

    # 3) resolve overlapping candidates: higher score, then longer span
    chosen: list[dict[str, Any]] = []
    for cand in sorted(candidates, key=lambda c: (-c["score"], -(c["end"] - c["start"]))):
        if any(_overlaps(cand, kept) for kept in chosen):
            continue
        chosen.append(cand)
    # Existing rules/hotwords keep priority in the output list; phonetic
    # candidates follow (each group ordered by position in the text).
    chosen.sort(key=lambda c: (0 if c.get("reason") != "phonetic_lexicon" else 1, c["start"]))

    corrected = text
    for cand in sorted(chosen, key=lambda c: -c["start"]):
        cand["applied"] = bool(cand["score"] >= AUTO_APPLY_THRESHOLD and cand["confidence"] == "high")
        if cand["applied"]:
            corrected = corrected[:cand["start"]] + cand["to"] + corrected[cand["end"]:]

    corrected = tidy_text(corrected)

    return {
        "original_text": text,
        "corrected_text": corrected,
        "corrections": chosen,
        "auto_corrected": corrected != text,
        "applied_from_terms": [c["from"] for c in chosen if c["applied"]],
    }


def correction_targets(result: dict[str, Any]) -> dict[str, set[str]]:
    """Map of allowed `from -> {to...}` replacements from candidate recall."""
    allowed: dict[str, set[str]] = {}
    for c in result.get("corrections") or []:
        allowed.setdefault(c.get("from", ""), set()).add(c.get("to", ""))
    return allowed


# ---------------------------------------------------------- clarification ----
# 常见低置信词的备选写法（配合声学置信度使用；没有命中时前端仍可手动改）
_CLARIFY_ALTERNATIVES = {
    "两份": ["二份", "两碗", "2份"],
    "一份": ["一碗", "1份"],
    "两碗": ["两份", "2碗"],
    "一斤": ["一包", "一袋"],
    "一点": ["一眼", "一些"],
    "三个": ["三只", "3个"],
    "身份证": ["居住证", "身份正"],
}


def clarify_candidates(term: str, scene_hint: str | None = None, limit: int = 5) -> list[str]:
    """候选替代写法：优先用纠错规则里的 target，其次常见数量/词汇备选。"""
    term = (term or "").strip()
    out: list[str] = []
    for rule in _load_rules():
        if term in rule["variants"] or term == rule["target"]:
            if rule["target"] not in out and rule["target"] != term:
                out.append(rule["target"])
        for v in rule["variants"]:
            if term != v and v != rule["target"] and (term == rule["target"] or term in v or v in term):
                if v not in out:
                    out.append(v)
    for alt in _CLARIFY_ALTERNATIVES.get(term, []):
        if alt != term and alt not in out:
            out.append(alt)
    return out[:limit]
