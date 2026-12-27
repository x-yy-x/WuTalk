# -*- coding: utf-8 -*-
"""会话级沟通状态（跨轮任务卡）。

持久化结构（sessions.state_json）：
{
  "scene": "hospital",
  "scene_name": "医院问诊",
  "status": "in_progress | waiting_confirmation | ready",
  "confirmed_facts": {"symptom": {"value": ["胸口闷"], "turn_id": "t_x", "evidence": ["turn:t_x"]}},
  "pending": [{"field": "medicine_name", "label": "药名", "question": "...", "severity": "high",
               "source_turn_id": "t_x", "kind": "missing_field", "asked_turn_id": "t_y"}],
  "updated_at": "2026-..."
}
"""
from __future__ import annotations

import copy
import difflib
import re
from datetime import datetime, timezone

from .wu_knowledge import CARDS

FACT_LABELS = {
    "symptom": "症状", "duration": "持续时间", "medicine_name": "药名", "dosage": "剂量",
    "allergy": "过敏史", "appointment_time": "预约时间", "food": "菜品", "materials": "材料",
    "quantity": "数量", "price": "价格", "location": "地点", "deadline": "时间",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _norm(text: str) -> str:
    return re.sub(r"[\s，。！？、；：,.!?;:]+", "", text or "")


def _scene_name(scene: str) -> str:
    return (CARDS.get(scene) or {}).get("name") or scene or "日常交流"


def _empty(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) == 0
    return False


def ensure_state(state: dict | None) -> dict:
    s = copy.deepcopy(state) if isinstance(state, dict) else {}
    s.setdefault("scene", "general")
    s.setdefault("scene_name", _scene_name(s.get("scene", "general")))
    s.setdefault("status", "in_progress")
    s.setdefault("confirmed_facts", {})
    s.setdefault("pending", [])
    return s


def update_state_from_turn(
    state: dict | None,
    *,
    understanding: dict | None,
    turn_id: str,
    speaker: str,
    text: str,
) -> dict:
    """把一轮结果合并进会话状态：事实累计、pending 问题生成/解决、追问关联。"""
    s = ensure_state(state)
    if isinstance(understanding, dict):
        scene = understanding.get("scene") or s.get("scene")
        if scene and (s.get("scene") in (None, "", "general") or scene != "general"):
            s["scene"] = scene
            s["scene_name"] = _scene_name(scene)
        ents = understanding.get("entities") or {}
        clar = understanding.get("clarification") or {}
        issues = clar.get("issues") or []
        missing_fields = {i.get("field") for i in issues if i.get("type") == "missing_field"}

        if speaker != "me":
            for field, value in ents.items():
                if _empty(value) or field in missing_fields:
                    continue
                s["confirmed_facts"][field] = {
                    "value": value,
                    "turn_id": turn_id,
                    "evidence": [f"turn:{turn_id}"],
                }
            # 已填上的字段对应的 pending 移除
            s["pending"] = [p for p in s["pending"] if p.get("field") not in s["confirmed_facts"]]
            # 当前轮重新计算原话确认类 pending
            s["pending"] = [p for p in s["pending"]
                            if not (p.get("source_turn_id") == turn_id and p.get("kind") == "confirm")]
            for issue in issues:
                itype = issue.get("type")
                if itype == "missing_field":
                    field = str(issue.get("field") or "")
                    if not field:
                        continue
                    item = {
                        "field": field,
                        "label": FACT_LABELS.get(field, field),
                        "question": issue.get("question") or "",
                        "severity": issue.get("severity") or "medium",
                        "source_turn_id": turn_id,
                        "kind": "missing_field",
                    }
                    existing = next((p for p in s["pending"] if p.get("field") == field), None)
                    if existing is not None:
                        asked = existing.get("asked_turn_id")
                        existing.update(item)
                        if asked:
                            existing["asked_turn_id"] = asked
                    else:
                        s["pending"].append(item)
                elif itype in ("low_asr_confidence", "ambiguous_term"):
                    term = str(issue.get("term") or "")
                    question = issue.get("question") or f"请确认原话中的“{term}”是否听对/是这个意思？"
                    item = {
                        "field": f"__confirm__:{turn_id}",
                        "label": "原话确认",
                        "question": question,
                        "severity": issue.get("severity") or "medium",
                        "source_turn_id": turn_id,
                        "kind": "confirm",
                        "term": term,
                        "candidates": issue.get("candidates") or [],
                    }
                    existing = next((p for p in s["pending"]
                                     if p.get("source_turn_id") == turn_id and p.get("kind") == "confirm"), None)
                    if existing is not None:
                        existing.update(item)
                    else:
                        s["pending"].append(item)
    if speaker == "me":
        # 我的轮次：把即将发出的追问与 pending 问题关联（asked_turn_id）
        text_norm = _norm(text)
        for p in s["pending"]:
            q = _norm(p.get("question") or "")
            if not q or not text_norm:
                continue
            similar = q in text_norm or text_norm in q or difflib.SequenceMatcher(None, q, text_norm).ratio() >= 0.75
            if similar:
                p["asked_turn_id"] = turn_id

    if s["pending"]:
        s["status"] = "waiting_confirmation"
    elif s["confirmed_facts"]:
        s["status"] = "ready"
    else:
        s["status"] = "in_progress"
    s["updated_at"] = utc_now()
    return s


def apply_field_answers(state: dict | None, turn_id: str, answers: dict) -> dict:
    """用户在确认接口直接回填字段值（如 {'medicine_name': '阿司匹林'}）。"""
    s = ensure_state(state)
    for field, raw in (answers or {}).items():
        field = str(field).strip()
        if not field:
            continue
        if isinstance(raw, list):
            value = [str(x).strip() for x in raw if str(x).strip()]
        else:
            value = str(raw).strip()
        if _empty(value):
            continue
        if field in ("symptom", "medicine_name", "materials", "food") and isinstance(value, str):
            value = [value]
        s["confirmed_facts"][field] = {
            "value": value,
            "turn_id": turn_id,
            "evidence": ["user_confirmed"],
        }
        s["pending"] = [p for p in s["pending"] if p.get("field") != field]
    if s["pending"]:
        s["status"] = "waiting_confirmation"
    elif s["confirmed_facts"]:
        s["status"] = "ready"
    else:
        s["status"] = "in_progress"
    s["updated_at"] = utc_now()
    return s
