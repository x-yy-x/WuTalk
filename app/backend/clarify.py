# -*- coding: utf-8 -*-
"""统一澄清引擎（通信不确定性管理）。

输入一轮理解结果（ASR 低置信/纠错候选/场景配置/实体），输出统一状态与澄清动作：
- UNCERTAIN  存在未解决的低置信 ASR 片段
- AMBIGUOUS  存在多种候选解释（未自动应用的纠错候选等）
- INCOMPLETE 场景关键信息缺失（strict 场景优先）
- CONFIRMED  用户已确认且无剩余问题
- UNDERSTOOD 信息明确

纯规则 + 场景配置（cards.json），不训练模型。
"""
from __future__ import annotations

from typing import Any


def evaluate_clarification(
    *,
    text: str,
    history: list[str] | None = None,
    scene: str | None = None,
    config: dict | None = None,
    doubts: list[str] | None = None,
    clarifications: list[dict] | None = None,
    corrections: list[dict] | None = None,
    entities: dict | None = None,
    confirmed: bool = False,
    extra_issues: list[dict] | None = None,
) -> dict[str, Any]:
    config = config or {}
    entities = entities or {}
    history = [h for h in (history or []) if isinstance(h, str)]
    ctx_text = " ".join([text or "", *history])
    strict = config.get("clarification_policy") == "strict"
    default_sev = "high" if strict else "medium"

    issues: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    warnings: list[str] = []

    # 1) 识别不确定（未解决的低置信 ASR 片段）
    for item in clarifications or []:
        term = str(item.get("term") or "").strip()
        if not term:
            continue
        issues.append({
            "type": "low_asr_confidence",
            "term": term,
            "confidence": item.get("confidence"),
            "candidates": list(item.get("candidates") or []),
            "severity": "high" if strict else "medium",
        })
        actions.append({"type": "confirm_text", "term": term,
                        "candidates": list(item.get("candidates") or [])})

    # 2) 语义/书写歧义：规则纠错里有未自动应用的候选
    for c in corrections or []:
        if not isinstance(c, dict) or c.get("applied"):
            continue
        frm, to = str(c.get("from") or ""), str(c.get("to") or "")
        if not frm or not to or frm == to:
            continue
        existing = next((i for i in issues if i["type"] == "low_asr_confidence"
                         and (frm in i["term"] or i["term"] in frm)), None)
        if existing is not None:
            if to not in existing["candidates"]:
                existing["candidates"].append(to)
            continue
        issues.append({
            "type": "ambiguous_term", "term": frm, "candidates": [frm, to],
            "evidence": c.get("evidence") or [], "severity": default_sev,
        })
        actions.append({"type": "choose_candidate", "term": frm, "candidates": [to]})

    # 3) 场景关键信息缺失（INCOMPLETE）
    def missing(field: str) -> bool:
        val = entities.get(field)
        if val is None:
            return True
        if isinstance(val, str):
            return not val.strip()
        if isinstance(val, (list, tuple, set, dict)):
            return len(val) == 0
        return False

    for rule in config.get("follow_ups") or []:
        field = str(rule.get("field") or "")
        if not field or not missing(field):
            continue
        req_present = [str(f) for f in (rule.get("require_present") or [])]
        if any(missing(f) for f in req_present):
            continue
        when_any = [str(w) for w in (rule.get("when_any") or [])]
        when_entities = [str(e) for e in (rule.get("when_entities") or [])]
        entity_hit = any(not missing(e) for e in when_entities)
        if not entity_hit and when_any and not any(w in ctx_text for w in when_any):
            continue
        skip_if_any = [str(w) for w in (rule.get("skip_if_any") or [])]
        if skip_if_any and any(w in (text or "") for w in skip_if_any):
            continue
        issue = {
            "type": "missing_field", "field": field,
            "severity": rule.get("severity") or default_sev,
            "question": rule.get("question") or "",
        }
        if rule.get("message"):
            issue["message"] = rule["message"]
        issues.append(issue)
        if rule.get("question"):
            actions.append({"type": "follow_up", "field": field,
                            "question": rule["question"]})
        if rule.get("warning") and rule["warning"] not in warnings:
            warnings.append(rule["warning"])

    # 3.5) 外部校验层追加的问题（如字面义与读音候选冲突 → ambiguous_term）
    for extra in extra_issues or []:
        if not isinstance(extra, dict) or not extra.get("type"):
            continue
        etype = extra["type"]
        dup = any(i.get("type") == etype and i.get("term") == extra.get("term") for i in issues)
        if not dup:
            issues.append(dict(extra))
        if extra.get("question"):
            actions.append({"type": "follow_up", "field": extra.get("field") or "",
                            "question": extra["question"]})

    # 4) 状态优先级：UNCERTAIN > AMBIGUOUS > INCOMPLETE > CONFIRMED / UNDERSTOOD
    types = {i["type"] for i in issues}
    if "low_asr_confidence" in types:
        state = "UNCERTAIN"
    elif "ambiguous_term" in types:
        state = "AMBIGUOUS"
    elif "missing_field" in types:
        state = "INCOMPLETE"
    elif confirmed:
        state = "CONFIRMED"
    else:
        state = "UNDERSTOOD"

    # strict 场景总是要确认；普通场景只有存在中/高严重度问题才需要
    requires = bool(issues) and (strict or any(i.get("severity") in ("high", "medium") for i in issues))

    return {
        "state": state,
        "strict": strict,
        "issues": issues,
        "actions": actions,
        "warnings": warnings,
        "requires_confirmation": bool(requires),
        "safety_note": config.get("safety_note") or None,
        "confirmed": bool(confirmed and not issues),
    }
