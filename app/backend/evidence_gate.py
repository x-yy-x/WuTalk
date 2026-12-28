# -*- coding: utf-8 -*-
"""证据校验层：方言词释义/纠错必须能回链到词典、读音候选或用户确认。

LLM 可以组织语言，但不能仅凭“普通话字面像得通”就自造方言词义
（例如把“客乐”解释成“客人高兴”）。本模块校验 LLM 的 dialect_terms，
并与规则/读音候选合并，冲突时降级为不确定/生成 ambiguous 澄清问题。
"""
from __future__ import annotations

import os
from typing import Any

from .wu_knowledge import LEXICON

# LLM 推测阈值：LLM 自评置信度换算为分数，达到阈值才允许保留该置信等级；
# 低于阈值仍会展示为 llm_guess（提示“推测，请确认”），但强制降为 low。
# 此前无词典/读音证据的 LLM 释义一律压到 low；现在默认阈值较低（0.30），
# 允许 high/medium/low 三种自评推测都保留，仍带 source=llm_guess 标记。
DEFAULT_LLM_SPECULATION_THRESHOLD = 0.30
_CONFIDENCE_SCORE = {"high": 0.85, "medium": 0.60, "low": 0.35}


def llm_speculation_threshold() -> float:
    raw = os.getenv("WUTALK_LLM_SPECULATION_THRESHOLD")
    if raw is None or not str(raw).strip():
        return DEFAULT_LLM_SPECULATION_THRESHOLD
    try:
        return min(1.0, max(0.0, float(raw)))
    except (TypeError, ValueError):
        return DEFAULT_LLM_SPECULATION_THRESHOLD


def llm_confidence_score(level: str | None) -> float:
    return _CONFIDENCE_SCORE.get(str(level or "medium").lower(), 0.60)


def _add_term(out: list[dict], seen: set, term: dict) -> None:
    key = (term.get("surface", ""), term.get("canonical", ""))
    if not term.get("surface") or key in seen:
        return
    seen.add(key)
    out.append(term)


def _meaning_related(a: str, b: str) -> bool:
    a, b = (a or "").strip(), (b or "").strip()
    if not a or not b:
        return True
    if a in b or b in a:
        return True
    chars_a = {c for c in a if "\u4e00" <= c <= "\u9fff"}
    chars_b = {c for c in b if "\u4e00" <= c <= "\u9fff"}
    return bool(chars_a & chars_b)


def rule_dialect_terms(explanations: list[dict], corrections: list[dict]) -> list[dict]:
    """从规则词条解释 + 纠错候选（含 phonetic_lexicon）构造证据化 dialect_terms。"""
    out: list[dict] = []
    seen: set = set()
    for card in explanations or []:
        if not isinstance(card, dict) or not card.get("term"):
            continue
        canonical = card.get("canonical") or card["term"]
        lex_row = LEXICON.get(canonical) or {}
        _add_term(out, seen, {
            "surface": card["term"],
            "canonical": canonical,
            "meaning": card.get("meaning") or "",
            "reading": card.get("reading") or lex_row.get("reading") or "",
            "reading_source": lex_row.get("reading_source") or "",
            "reading_confidence": lex_row.get("reading_confidence") or "",
            "evidence": list(card.get("evidence") or []) + ([f"lexicon:{canonical}"] if canonical in LEXICON else []),
            "confidence": card.get("confidence") or "medium",
            "source": "lexicon",
        })
    for c in corrections or []:
        if not isinstance(c, dict):
            continue
        reason = str(c.get("reason") or "")
        frm, to = str(c.get("from") or ""), str(c.get("to") or "")
        if not frm or not to or frm == to:
            continue
        if "phonetic" not in reason and not c.get("applied"):
            continue
        lex = LEXICON.get(to) or {}
        meaning = lex.get("meaning") or ""
        if not meaning:
            # 纠错目标不在词典里时不生成方言词释义卡（只保留 corrections）
            continue
        _add_term(out, seen, {
            "surface": frm,
            "canonical": to,
            "meaning": meaning,
            "reading": lex.get("reading") or "",
            "reading_source": lex.get("reading_source") or "",
            "reading_confidence": lex.get("reading_confidence") or "",
            "evidence": list(c.get("evidence") or []) + [f"lexicon:{to}"],
            "confidence": "high" if c.get("applied") else "medium",
            "source": "phonetic" if "phonetic" in reason else "lexicon",
        })
    return out


def validate_dialect_terms(
    model_terms: list[Any] | None,
    *,
    work: str,
    original: str,
    rule_terms: list[dict],
    corrections: list[dict],
) -> tuple[list[dict], list[dict]]:
    """合并规则词条与 LLM dialect_terms 并做证据校验。

    Returns (dialect_terms, conflict_issues).
    """
    out: list[dict] = []
    seen: set = set()
    conflict_issues: list[dict] = []

    # 1) 规则/读音证据优先
    for term in rule_terms:
        _add_term(out, seen, dict(term))

    # 2) LLM 输出的方言词释义
    for item in model_terms or []:
        if hasattr(item, "model_dump"):
            data = item.model_dump()
        elif isinstance(item, dict):
            data = item
        else:
            continue
        surface = str(data.get("surface") or "").strip()
        if not surface or (surface not in work and surface not in original):
            continue
        canonical = str(data.get("canonical") or "").strip() or surface
        meaning = str(data.get("meaning") or "").strip()
        reading = str(data.get("reading") or "").strip()
        evidence = list(data.get("evidence") or [])
        conf = data.get("confidence") if data.get("confidence") in ("high", "medium", "low") else "medium"

        lex = LEXICON.get(canonical)
        suggestion = next(
            (c for c in corrections or []
             if isinstance(c, dict) and c.get("from") == surface and c.get("to")
             and c.get("to") != surface),
            None,
        )

        if lex is not None or canonical in {t["canonical"] for t in rule_terms}:
            lex_meaning = (lex or {}).get("meaning") or next(
                (t.get("meaning", "") for t in rule_terms if t.get("canonical") == canonical), "")
            if not meaning:
                meaning = lex_meaning
            elif lex_meaning and not _meaning_related(meaning, lex_meaning):
                # LLM 给的字面义与词典义不相关 → 采用词典义（不让字面义冒充方言释义）
                meaning = lex_meaning
                evidence.append("evidence_gate:lexicon_meaning_used")
            _add_term(out, seen, {
                "surface": surface,
                "canonical": canonical,
                "meaning": meaning,
                "reading": reading or (lex or {}).get("reading", ""),
                "reading_source": (lex or {}).get("reading_source", ""),
                "reading_confidence": (lex or {}).get("reading_confidence", ""),
                "evidence": list(dict.fromkeys(evidence + [f"lexicon:{canonical}"])),
                "confidence": "high" if lex else conf,
                "source": "lexicon",
            })
            continue

        if suggestion is not None and str(suggestion.get("to")) in LEXICON:
            canon = str(suggestion["to"])
            lex2 = LEXICON.get(canon) or {}
            lex_meaning = lex2.get("meaning") or ""
            # 冲突：LLM 坚持按字面/给出与词典音近候选无关的含义
            literal_conflict = (
                (canonical == surface and canon != surface)
                or (meaning and lex_meaning and not _meaning_related(meaning, lex_meaning))
            )
            if literal_conflict:
                conflict_issues.append({
                    "type": "ambiguous_term",
                    "term": surface,
                    "candidates": [surface, canon],
                    "severity": "high",
                    "question": f"“{surface}”可能是沪语“{canon}”（{lex_meaning}），不是字面意思；请确认一下好吗？",
                    "evidence": [f"phonetic:{surface}≈{canon}", f"lexicon:{canon}"],
                })
            _add_term(out, seen, {
                "surface": surface,
                "canonical": canon,
                "meaning": lex_meaning or meaning,
                "reading": lex2.get("reading", ""),
                "reading_source": lex2.get("reading_source", ""),
                "reading_confidence": lex2.get("reading_confidence", ""),
                "evidence": list(dict.fromkeys(evidence + list(suggestion.get("evidence") or [])
                                               + [f"phonetic:{surface}≈{canon}", f"lexicon:{canon}"])),
                "confidence": "high" if suggestion.get("applied") else "medium",
                "source": "phonetic",
            })
            continue

        # 无任何词典/读音依据 → 仍标为 LLM 推测，但按阈值保留模型自评置信度
        # （阈值可通过 WUTALK_LLM_SPECULATION_THRESHOLD 调整）。
        reported = conf if conf in ("high", "medium", "low") else "medium"
        threshold = llm_speculation_threshold()
        score = llm_confidence_score(reported)
        if score >= threshold:
            kept_confidence = reported
            marker_ev = "llm:speculation_allowed"
        else:
            kept_confidence = "low"
            marker_ev = "llm:below_speculation_threshold"
        _add_term(out, seen, {
            "surface": surface,
            "canonical": canonical,
            "meaning": meaning,
            "reading": reading,
            "evidence": list(dict.fromkeys(evidence + ["llm:guess_unverified", marker_ev])),
            "confidence": kept_confidence,
            "source": "llm_guess",
        })

    return out, conflict_issues
