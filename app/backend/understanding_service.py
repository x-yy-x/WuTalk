"""Run with python -m uvicorn app.backend.understanding_service:app --port 8003."""
import difflib
import json
import os
import re
import time
from typing import Literal

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import wu_llm
from .clarify import evaluate_clarification
from .correction import analyze_corrections, clarify_candidates, tidy_text
from .evidence_gate import rule_dialect_terms, validate_dialect_terms
from .wu_knowledge import (
    CANDIDATE, CARDS, LEXICON, PRICE, QUANTITY, entities, explain, intent_reply,
    scene_for, translate_rules,
)

app = FastAPI(title="WuTalk · 沪语理解与翻译", version="1.0")
Direction = Literal["wu2cmn", "cmn2wu"]


class Turn(BaseModel):
    text: str = Field(max_length=500)


class Context(BaseModel):
    history: list[str | Turn] = Field(default_factory=list)

    def recent(self):
        return [(t if isinstance(t, str) else t.text)[-300:] for t in self.history[-4:]]


class Span(BaseModel):
    term: str = Field(min_length=1, max_length=500)
    confidence: float | None = None


class Hotword(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    source: str = Field(alias="from", min_length=1, max_length=20)
    target: str = Field(alias="to", min_length=1, max_length=20)


class AcousticCandidate(BaseModel):
    """ASR CTC candidate re-scoring hint (from/asr_engine.py, optional)."""
    model_config = ConfigDict(populate_by_name=True)
    source: str = Field(alias="from", min_length=1, max_length=30)
    target: str = Field(alias="to", min_length=1, max_length=30)
    start: int | None = None
    end: int | None = None
    acoustic_delta: float = 0.0
    acoustic_support: Literal["support", "against", "neutral"] = "neutral"


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=500)
    context: Context = Field(default_factory=Context)
    low_conf_spans: list[Span] = Field(default_factory=list)
    hotwords: list[Hotword] = Field(default_factory=list, max_length=50)
    acoustic_candidates: list[AcousticCandidate] = Field(default_factory=list, max_length=10)
    scene_description: str | None = Field(default=None, max_length=200)
    confirmed: bool = False
    mandarin_override: str | None = Field(default=None, max_length=1000)


class TranslateInput(Input):
    direction: Direction | None = None
    style: Literal["casual", "polite"] = "casual"


class SummaryTurn(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    speaker: Literal["other", "me"] = "other"
    text: str = Field(min_length=1, max_length=400)


class SummaryInput(BaseModel):
    turns: list[SummaryTurn] = Field(min_length=1, max_length=30)


class SummaryItem(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    evidence: list[str] = Field(default_factory=list, max_length=6)


class SummaryModel(BaseModel):
    summary: str = Field(min_length=1, max_length=600)
    todos: list[SummaryItem] = Field(default_factory=list, max_length=8)
    facts: list[SummaryItem] = Field(default_factory=list, max_length=10)
    materials: list[SummaryItem] = Field(default_factory=list, max_length=10)


SUMMARY_SYSTEM = (
    "你是上海话双向沟通助手的会话整理模块。只根据用户给出的带 id 的对话轮次输出一个 JSON 对象，禁止编造未出现的信息。"
    "summary 用一两句中文概述对话；todos 只列对话中尚未完成、接下来要做的事；"
    "facts 只列已经明确说出的关键事实；materials 只列明确提到的证件或材料。"
    "每条 todo/fact/material 必须带 evidence 数组，元素只能取自对应对话轮次的 id；找不到依据就不要输出这一条。"
    "没有内容就用空数组，不要解释。"
)


def _clean_summary_items(items, allowed):
    out, seen = [], set()
    for item in items:
        evidence = list(dict.fromkeys(e for e in item.evidence if e in allowed))
        if not evidence:
            continue  # 关键事实必须能回溯到原话，找不到依据的丢弃
        text = item.text.strip()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append({"text": text, "evidence": evidence, "status": "待确认"})
    return out


@app.post("/api/summarize")
async def summarize(req: SummaryInput):
    """UC-06：对话摘要 / 待办 / 材料清单（LLM 优先，失败或缺配置时退化为轮次统计）。"""
    start = time.perf_counter()
    allowed = {t.id for t in req.turns}
    dialog = []
    for t in req.turns:
        # 只喂原始对话文本：B 的 LLM 释义/转述可能回答或扩写问题，不能当作用户原话作为摘要依据。
        dialog.append({"id": t.id,
                       "speaker": "对方（沪语）" if t.speaker == "other" else "我（普通话）",
                       "text": t.text})
    prompt = [
        {"role": "system", "content": SUMMARY_SYSTEM},
        {"role": "user", "content": json.dumps({"对话": dialog}, ensure_ascii=False)},
    ]
    model, mode = await wu_llm.complete(prompt, SummaryModel, max_tokens=512)
    if model:
        summary = {
            "summary": model.summary.strip(),
            "todos": _clean_summary_items(model.todos, allowed),
            "facts": _clean_summary_items(model.facts, allowed),
            "materials": _clean_summary_items(model.materials, allowed),
        }
    else:
        other = sum(1 for t in req.turns if t.speaker == "other")
        me = len(req.turns) - other
        summary = {
            "summary": f"本会话共 {len(req.turns)} 轮对话：对方讲沪语 {other} 轮，我用普通话表达 {me} 轮。（LLM 未参与，仅统计轮次）",
            "todos": [], "facts": [], "materials": [],
        }
    return {"summary": summary, "mode": mode, "turns_used": len(req.turns),
            "timing_ms": round((time.perf_counter() - start) * 1000, 1), "error": None}


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    return JSONResponse(status_code=422, content={
        "asr": None, "understanding": None, "generation": None,
        "error": {"code": "BAD_REQUEST", "message": str(exc.errors()[0]["loc"][-1]) + " 参数无效"},
    })


def reload_lexicon_state():
    """Reload shanghai.csv into wu_knowledge + clear phonetic caches."""
    from . import phonetic
    from .wu_knowledge import reload_lexicon

    count = reload_lexicon()
    phonetic.clear_lexicon_caches()
    return count


@app.post("/api/lexicon/reload")
def lexicon_reload():
    count = reload_lexicon_state()
    return {"ok": True, "terms": count}


@app.get("/health")
def health():
    cfg = wu_llm.llm_config()
    return {"status": "ok", "terms": len(LEXICON), "scenes": list(CARDS),
            "llm_configured": bool(cfg["base"]), "llm_provider": cfg["provider"],
            "llm_model": cfg["model"] if cfg["base"] else None}


def prepare(req, reverse=False):
    """Return history/scene/cards/doubts plus correction analysis on the original text.

    Correction candidate recall runs on A's output (text + low_conf_spans), using
    history, scene and personal hotwords; high-confidence candidates are applied.
    """
    history = req.context.recent()
    raw_scene = scene_for(req.text, history)
    desc = (req.scene_description or "").strip() or None
    desc_scene = scene_for(desc, []) if desc else "general"
    hint_scene = desc_scene if desc_scene != "general" else raw_scene
    spans = [item.term for item in req.low_conf_spans if item.term in req.text]
    hot = [{"from": h.source, "to": h.target} for h in req.hotwords]
    acoustic = [
        {"from": a.source, "to": a.target, "start": a.start, "end": a.end,
         "acoustic_delta": a.acoustic_delta, "acoustic_support": a.acoustic_support}
        for a in req.acoustic_candidates
    ]
    if reverse:
        corr = {"original_text": req.text, "corrected_text": req.text,
                "corrections": [], "auto_corrected": False}
    else:
        corr = analyze_corrections(
            req.text, history=history,
            low_conf_spans=[x.model_dump() for x in req.low_conf_spans],
            scene_hint=hint_scene, hotwords=hot, acoustic_hints=acoustic,
        )
    work = corr["corrected_text"]
    work_scene = scene_for(work, history) if work != req.text else raw_scene
    if desc_scene != "general":
        scene = desc_scene
    else:
        scene = work_scene
    remaining_spans = [s for s in spans if s in work]
    cards = explain(work, remaining_spans, reverse)
    doubts = list(dict.fromkeys(remaining_spans + [e["term"] for e in cards if e["confidence"] == "low"]))
    return history, scene, cards, doubts, corr


def _apply_corrections(original, corrections):
    text = original
    # apply right-to-left by original offsets when available; fallback replace
    for c in sorted([c for c in corrections if c.get("applied")], key=lambda x: -x.get("start", 0)):
        if "start" in c and "end" in c:
            text = text[:c["start"]] + c["to"] + text[c["end"]:]
        else:
            text = text.replace(c["from"], c["to"])
    return tidy_text(text)


def _same_facts(a, b):
    """Reject corrections/translations that change explicit prices, counts, digits or negation."""
    for regex in (PRICE, QUANTITY, re.compile(r"\d+")):
        if regex.findall(a) != regex.findall(b):
            return False
    negation = r"不|勿|没|呒|覅|别放|免辣"
    return bool(re.search(negation, a)) == bool(re.search(negation, b))


def _spans_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return not (a_end <= b_start or a_start >= b_end)


def _is_common_mandarin_word(word: str) -> bool:
    """True when a span is already a frequent Mandarin dictionary word."""
    try:
        import jieba
        jieba.setLogLevel(60)
        jieba.initialize()
        return bool(jieba.dt.FREQ.get(word))
    except Exception:  # noqa: BLE001
        return False


def merge_llm_corrections(original, corr, model):
    """Merge LLM choices with candidate recall.

    - Candidates from recall: LLM may select them, becoming applied with llm:context.
    - Free-form LLM corrections: accepted only as *speculative, unapplied* candidates
      (reason=llm_speculation) when the model confidence passes the speculation
      threshold (WUTALK_LLM_SPECULATION_THRESHOLD).  They surface for user
      confirmation instead of silently rewriting the transcript.
    """
    from .evidence_gate import llm_confidence_score, llm_speculation_threshold

    corrections = [dict(c) for c in (corr.get("corrections") or [])]
    if model is not None:
        model_corrections = list(getattr(model, "corrections", []) or [])
        chosen = {(c.from_, c.to) for c in model_corrections}
        existing_pairs = {(c.get("from"), c.get("to")) for c in corrections}
        existing_spans = [(c.get("start"), c.get("end")) for c in corrections
                          if isinstance(c.get("start"), int) and isinstance(c.get("end"), int)]
        for c in corrections:
            if not c.get("applied") and (c["from"], c["to"]) in chosen:
                c["applied"] = True
                c["confidence"] = "high"
                c["evidence"] = list(dict.fromkeys(list(c.get("evidence") or []) + ["llm:context"]))
        threshold = llm_speculation_threshold()
        for item in model_corrections:
            frm, to = str(getattr(item, "from_", "") or "").strip(), str(getattr(item, "to", "") or "").strip()
            if not frm or not to or frm == to or (frm, to) in existing_pairs:
                continue
            if len(frm) > 12 or len(to) > 12 or frm not in original:
                continue
            conf = getattr(item, "confidence", "medium") or "medium"
            if conf not in ("high", "medium", "low"):
                conf = "medium"
            if llm_confidence_score(conf) < threshold:
                continue
            llm_reason = str(getattr(item, "reason", "") or "").strip().lower()
            llm_evidence = list(getattr(item, "evidence", []) or [])
            is_context = (llm_reason in ("llm_context", "context", "context_correction")
                          or "llm:context" in llm_evidence)
            if is_context and len(to) != len(frm):
                # 上下文同音纠错必须逐字替换，禁止借机加字/删字（如 侬好→侬弄好）。
                continue
            start = original.find(frm)
            end = start + len(frm)
            if any(_spans_overlap(start, end, s, e) for s, e in existing_spans if isinstance(s, int) and isinstance(e, int)):
                continue
            applied = bool(is_context and conf in ("high", "medium"))
            if is_context:
                reason = "llm_context"
                evidence = list(dict.fromkeys(["llm:context"] + llm_evidence))
            else:
                reason = "llm_speculation"
                evidence = list(dict.fromkeys(["llm:inference"] + llm_evidence))
            corrections.append({
                "from": frm, "to": to, "start": start, "end": end,
                "reason": reason,
                "evidence": evidence,
                "confidence": conf,
                "score": round(llm_confidence_score(conf), 2),
                "applied": applied,
            })
            existing_pairs.add((frm, to))
            existing_spans.append((start, end))
        # The model may record a corrected canonical form in dialect_terms
        # without repeating it in corrections.  Apply that same-length,
        # lexicon-backed canonicalization so corrected_text stays consistent
        # with the annotation (e.g. an ASR homophone becomes the canonical word).
        for term in list(getattr(model, "dialect_terms", []) or []):
            frm = str(getattr(term, "surface", "") or "").strip()
            to = str(getattr(term, "canonical", "") or "").strip()
            if (not frm or not to or frm == to or len(frm) != len(to)
                    or len(frm) > 12 or frm not in original or to not in LEXICON
                    or (frm, to) in existing_pairs
                    or _is_common_mandarin_word(frm)):
                # Already-standard Mandarin words are not rewritten from a
                # dialect-term annotation alone; that needs an explicit
                # correction with context evidence.
                continue
            start = original.find(frm)
            end = start + len(frm)
            if any(_spans_overlap(start, end, s, e)
                   for s, e in existing_spans if isinstance(s, int) and isinstance(e, int)):
                continue
            evidence = list(dict.fromkeys(
                ["llm:context", "llm:dialect_term"]
                + list(getattr(term, "evidence", []) or [])
            ))
            corrections.append({
                "from": frm, "to": to, "start": start, "end": end,
                "reason": "llm_context", "evidence": evidence,
                "confidence": "medium",
                "score": round(llm_confidence_score("medium"), 2),
                "applied": True,
            })
            existing_pairs.add((frm, to))
            existing_spans.append((start, end))
    corrected = _apply_corrections(original, corrections)
    if not _same_facts(original, corrected):
        # 用户自己确认/纠正过的个人词条（personal_feedback）视为可信，允许改变量词等（如 两份→两碗）
        trusted = [c for c in corrections if c.get("applied") and c.get("reason") == "personal_feedback"]
        if trusted:
            for c in corrections:
                if c.get("applied") and c not in trusted:
                    c["applied"] = False
            corrected = _apply_corrections(original, corrections)
        else:
            # Safety: if facts changed (should not happen for alias rules), keep only rule-applied ones
            rule_only = [c for c in corrections if c.get("applied") and c.get("reason") != "llm"]
            corrected = _apply_corrections(original, rule_only)
            if not _same_facts(original, corrected):
                corrected = original
                for c in corrections:
                    c["applied"] = False
    return corrected, corrections


def _safe_natural_reply(value):
    value = (value or "").strip()
    if not value:
        return ""
    if re.search(r"\d|[元块侬伐搿呒勿覅唻]|几钿|哪能|啥|辰光|事体|物事|有货|卖完|售罄|还有的|保证|肯定", value):
        return ""
    return value


def _norm_reply(text):
    return re.sub(r"[\s，。！？、；：,.!?;:]+", "", text or "")


def _reply_ok(value, source, mandarin=None, intent=None, food=None):
    """Natural, non-dialect reply from 我 to 对方 that does not echo the question / misread the role."""
    value = _safe_natural_reply(value)
    if not value:
        return ""
    a = _norm_reply(value)
    if not a:
        return ""
    for ref in (source, mandarin):
        b = _norm_reply(ref)
        if b and (a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.78):
            return ""
    is_question = bool(re.search(r"[？?]|吗|伐|有没有|有勿有|几钿|多少钱|什么|怎么|哪能|几点|哪里", source or ""))
    # 对方告知信息（如今天有某菜），我不该反问“有没有/还有吗”，应做决定/追问价格或道谢
    if intent == "介绍菜品" and not is_question and re.search(r"[？?]|吗|有没有|还有", value):
        return ""
    # 对方在问有没有某菜/某价格时，我不能把同类问句原样问回去
    if intent in ("询问菜品", "询问价格") and food and food in value and re.search(
            r"有没有|有勿有|有吗|还有吗|多少钱|几钿|[？?]", value):
        return ""
    return value


def contextual_reply(text, scene, intent, fallback, data):
    """Rules-mode / fallback reply that references the dish/material and does not echo the question."""
    foods = data.get("food") or []
    food = foods[0] if foods else None
    if scene == "cafeteria_ordering" and food:
        if intent == "询问菜品":
            if re.search(r"吃啥|有啥|有什么", text):
                return f"我想吃{food}，多少钱一份呀？"
            if re.search(r"有没有|有勿有|有.*[伐吗？?]|还有", text):
                return f"我帮您问问有没有{food}哦。"
            return f"{food}多少钱一份呀？"
        if intent == "询问价格":
            return f"我帮您问问阿姨{food}多少钱哦。"
        if intent == "介绍菜品":
            return f"那我要一份{food}，谢谢阿姨。"
        if intent == "点餐":
            return f"好的，来一份{food}，谢谢。"
        if intent == "告知价格":
            return f"好的，那来一份{food}吧，谢谢。"
        if intent == "说明忌口":
            return f"好的，这份{food}不要放辣，谢谢。"
    if scene == "community_service" and intent == "咨询材料":
        mats = data.get("materials") or []
        if mats:
            return f"好的，带{ '、'.join(mats) }就可以了吗？"
    return fallback


def _collect_phonetic_hints(original, corr):
    """给 LLM 的沪语读音候选（来自规则纠错 + 可选 phonetic 模块），不是硬编码变体表。"""
    hints = []
    seen = set()

    def add(surface, canonical, meaning, similarity, evidence, confidence):
        if not surface or not canonical or surface == canonical:
            return
        key = (surface, canonical)
        if key in seen:
            return
        seen.add(key)
        lex = LEXICON.get(canonical, {})
        reading = str(lex.get("reading") or "").strip()
        if not reading:
            try:
                from .phonetic import word_reading_options
                opts = word_reading_options(canonical)
                reading = " ".join(opts[0]) if opts else ""
            except Exception:  # noqa: BLE001
                reading = ""
        hints.append({
            "surface": surface,
            "canonical": canonical,
            "meaning": meaning or "",
            "reading": reading,
            "reading_source": str(lex.get("reading_source") or "").strip(),
            "reading_confidence": str(lex.get("reading_confidence") or "").strip(),
            "similarity": similarity,
            "evidence": list(evidence or []),
            "confidence": confidence,
        })

    for c in (corr or {}).get("corrections") or []:
        if "phonetic" not in str(c.get("reason") or ""):
            continue
        lex = LEXICON.get(c.get("to", ""), {})
        add(c.get("from", ""), c.get("to", ""), lex.get("meaning", ""),
            c.get("similarity"), c.get("evidence"),
            "high" if c.get("applied") else "medium")
    try:  # 可选依赖：phonetic.py 由资源层提供
        from .phonetic import phonetic_candidates
        for c in phonetic_candidates(original, top_k=15) or []:
            if float(c.get("similarity") or 0) < 0.75:
                continue  # 低相似度近音词不入 prompt，避免把普通话常用词当方言词
            lex = LEXICON.get(c.get("to", ""), {})
            add(c.get("from", ""), c.get("to", ""), lex.get("meaning", ""),
                c.get("similarity"), c.get("evidence"),
                "high" if c.get("applied") else "medium")
    except Exception:  # noqa: BLE001
        pass
    return hints[:10]


def _clarifications(req, doubts, work, scene):
    span_conf = {s.term: s.confidence for s in req.low_conf_spans}
    items = []
    for term in doubts:
        if term and term in work:
            items.append({
                "term": term,
                "confidence": span_conf.get(term),
                "candidates": clarify_candidates(term, scene),
            })
    return items


def _grounded_value(value, ctx):
    if isinstance(value, str):
        v = value.strip()
        return v if v and v in ctx else None
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, str) and item.strip() and item.strip() in ctx and item.strip() not in out:
                out.append(item.strip())
        return out
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value if str(value) in ctx else None
    return None


_GENERIC_MEDICINE = {"药", "药片", "吃药", "买药", "配药", "那种药", "那个药", "这种药", "这个药"}
_MEDICINE_STOPWORDS = ("那个", "那种", "这个", "这种", "哪种", "之前", "以前", "老早", "吃过",
                       "医生", "开", "记得", "白色", "小丸", "名字", "叫", "是", "个", "买", "配",
                       "照片", "相片", "名片", "卡片", "图片")


def _clean_medicine_names(value):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if not isinstance(item, str):
            continue
        v = item.strip()
        if not v or v in _GENERIC_MEDICINE:
            continue
        if any(w in v for w in _MEDICINE_STOPWORDS):
            continue
        if v.endswith(("药片", "药丸", "小丸子", "照片", "相片", "名片", "卡片", "图片")):
            continue
        if v not in out:
            out.append(v)
    return out


def merge_scene_fields(data, model, work, history, scene_config):
    """把 LLM 按场景配置提取的字段做原文依据校验后合并进 entities。"""
    fields = getattr(model, "fields", None) if model is not None else None
    if not isinstance(fields, dict):
        return data
    ctx = work + " " + " ".join(history or [])
    list_fields = {"symptom", "medicine_name", "materials", "food"}
    for field in scene_config.get("important_entities") or []:
        raw = fields.get(field)
        if field == "medicine_name":
            raw = _clean_medicine_names(raw)
        grounded = _grounded_value(raw, ctx)
        if grounded in (None, "", []):
            continue
        current = data.get(field)
        if isinstance(grounded, list):
            if isinstance(current, list):
                merged = list(current)
                for item in grounded:
                    if item not in merged:
                        merged.append(item)
                if merged:
                    data[field] = merged
            elif current in (None, "", []):
                data[field] = grounded if field in list_fields else "、".join(grounded)
            # 规则抽取已有标量值（如 quantity/dosage）时保留规则结果
        elif current in (None, "", []):
            data[field] = grounded
    return data


_OUTPUT_TEMPLATES = {
    "medical_summary": {
        "title": "给医生看的信息卡（待确认）",
        "fields": [("symptom", "症状"), ("duration", "持续时间"), ("medicine_name", "药名"),
                   ("dosage", "剂量"), ("allergy", "过敏史"), ("appointment_time", "预约时间")],
        "note": "信息来自对话原话，未经医生核实；仅供沟通辅助，不能替代医生诊断或用药建议。",
    },
    "material_checklist": {
        "title": "办事材料清单（待确认）",
        "fields": [("materials", "材料"), ("location", "地点"), ("deadline", "时间")],
        "note": "清单只摘录对话中明确提到的内容，具体要求请以办事窗口为准。",
    },
    "order_summary": {
        "title": "点餐信息（待确认）",
        "fields": [("food", "菜品"), ("materials", "食材"), ("quantity", "数量"), ("price", "价格")],
        "note": "数量和价格以窗口实际为准；未听清的内容请先确认。",
    },
}


def _fmt_entity_value(value):
    if value in (None, "", []):
        return ""
    if isinstance(value, list):
        return "、".join(str(v) for v in value if str(v).strip())
    return str(value)


def build_output_cards(scene_config, entities):
    cards = []
    for tpl in scene_config.get("output_templates") or []:
        spec = _OUTPUT_TEMPLATES.get(tpl)
        if not spec:
            continue
        items = []
        for key, label in spec["fields"]:
            val = _fmt_entity_value(entities.get(key))
            if val:
                items.append({"field": key, "label": label, "value": val, "status": "待确认"})
            elif tpl == "medical_summary":
                items.append({"field": key, "label": label, "value": "待补充", "status": "缺少"})
        if tpl != "medical_summary" and not items:
            continue
        cards.append({"template": tpl, "title": spec["title"], "items": items,
                      "note": spec["note"], "status": "待确认"})
    return cards


def safe_translation(text, value, baseline):
    """Reject changes to explicit prices, counts, digits and important negations."""
    for regex in (PRICE, QUANTITY, re.compile(r"\d+")):
        if regex.findall(text) != regex.findall(value):
            return baseline
    negation = r"不|勿|没|呒|覅|别放|免辣"
    if bool(re.search(negation, text)) != bool(re.search(negation, value)):
        return baseline
    if value.startswith(("对方", "用户询问", "用户想", "这句话")):
        return baseline
    for subject in ("我", "阿姨", "爷叔", "师傅"):
        if text.startswith(subject) and subject not in value:
            return baseline
    if text.startswith("阿拉") and "我们" not in value:
        return baseline
    value = value.strip() or baseline
    if text[-1] in "？。！?!" and value[-1] not in "？。！?!.":
        value += text[-1]
    return value


def mandarin_wording(text):
    # 个 can be a possessive particle as well as a classifier. Limit this
    # substitution to unambiguous building locations followed by fixtures.
    text = re.sub(r"(楼道|走廊|楼梯间|屋里|家里|小区)个(?=灯|门|窗|水管|电梯)", r"\1的", text)
    return text.replace("晓得", "知道")


@app.post("/api/understand")
async def understand(req: Input):
    start = time.perf_counter()
    original = req.text
    history, scene, cards, doubts, corr = prepare(req)
    work = corr["corrected_text"]
    intent, reply = intent_reply(work, scene)
    reply_alt = ""
    mandarin = translate_rules(work, False, "casual")
    mode, model = "rules", None
    phonetic_hints = _collect_phonetic_hints(original, corr)
    # The rule-based Mandarin draft is only for the no-LLM fallback; feeding it
    # to the LLM anchors answers to literal/unnatural glosses.
    prompt = wu_llm.messages(work, history, scene, cards, "understand", None,
                             {"intent": intent, "mandarin": "", "reply": reply},
                             correction=corr, scene_description=req.scene_description,
                             scene_config=CARDS.get(scene, {}), phonetic_hints=phonetic_hints)
    model, mode = await wu_llm.complete(prompt, wu_llm.Interpretation)
    corrected_text, corrections = merge_llm_corrections(original, corr, model)
    if corrected_text != work:
        work = corrected_text
        new_scene = scene_for(work, history)
        if new_scene != "general":
            scene = new_scene
        spans_now = [s.term for s in req.low_conf_spans if s.term in work]
        cards = explain(work, spans_now, False)
        doubts = list(dict.fromkeys(spans_now + [e["term"] for e in cards if e["confidence"] == "low"]))
        intent, reply = intent_reply(work, scene)
        mandarin = translate_rules(work, False, "casual")
    llm_reply_used = False
    if model:
        if scene == "general":
            scene = model.scene
        if intent in {"陈述", "询问", "咨询办事"}:
            intent = model.intent
        pre_data = entities(work, history, scene)
        food_hint = (pre_data.get("food") or [None])[0]
        natural = _reply_ok(model.reply, work, mandarin, intent, food_hint)
        alt = _reply_ok(getattr(model, "reply_alt", ""), work, mandarin, intent, food_hint)
        if natural:
            reply = natural
            llm_reply_used = True
            if alt and alt != reply:
                reply_alt = alt
        elif alt:
            reply = alt
            llm_reply_used = True
        mandarin = safe_translation(work, model.mandarin, mandarin)
    mandarin = mandarin_wording(mandarin)
    data = entities(work, history, scene)
    scene_config = CARDS.get(scene, {})
    if model and scene == "cafeteria_ordering":
        for field in ("food", "materials"):
            if not data[field]:
                data[field] = list(dict.fromkeys(s for s in getattr(model, field) if s and s in work))
    if model and scene_config.get("important_entities"):
        data = merge_scene_fields(data, model, work, history, scene_config)
    if not llm_reply_used:
        reply = contextual_reply(work, scene, intent, reply, data)
    elif scene == "cafeteria_ordering" and data.get("food") and not (data["food"][0] in reply or reply_alt):
        # LLM reply is fine, still keep an alt that names the dish when missing
        if not reply_alt:
            reply_alt = contextual_reply(work, scene, intent, "", data) or reply_alt
    evidence = ["scene:" + scene] if scene != "general" else []
    if history and (scene_for(work, []) == "general" and scene != "general"
                    or any(food not in work for food in data["food"])):
        evidence.append("context:history")
    if any(c.get("applied") for c in corrections):
        evidence.extend(e for c in corrections if c.get("applied") for e in c.get("evidence", []))
        evidence = list(dict.fromkeys(evidence))
    if doubts:
        # Never promote an uncertain ASR span to an established fact.
        first = doubts[0]
        reply = f"“{first}”这个词我有点拿不准，麻烦您再确认一下好吗？"
        reply_alt = ""
        for key in ("food", "materials"):
            data[key] = [s for s in data[key] if not any(s in d or d in s for d in doubts)]
        for key in ("price", "quantity"):
            if data[key] and any(d in data[key] or data[key] in d for d in doubts):
                data[key] = None
    if req.mandarin_override and req.mandarin_override.strip():
        # 外部 AST（如百炼）给出的普通话译文优先于本地规则/LLM 直译。
        mandarin = req.mandarin_override.strip()
    rule_terms = rule_dialect_terms(cards, corrections)
    dialect_terms, conflict_issues = validate_dialect_terms(
        getattr(model, "dialect_terms", None) if model is not None else None,
        work=work, original=original, rule_terms=rule_terms, corrections=corrections,
    )
    clar_items = _clarifications(req, doubts, work, scene) if doubts else []
    clarification = evaluate_clarification(
        text=work, history=history, scene=scene, config=CARDS.get(scene, {}),
        doubts=doubts, clarifications=clar_items, corrections=corrections,
        entities=data, confirmed=bool(req.confirmed), extra_issues=conflict_issues,
    )
    result = dict(scene=scene, intent=intent, entities=data, explanations=cards,
                  suggested_response=reply, suggested_response_alt=reply_alt or None,
                  summary=None,
                  needs_confirmation=bool(doubts) or clarification["requires_confirmation"],
                  clarifications=clar_items,
                  clarification=clarification,
                  dialect_terms=dialect_terms,
                  confidence="low" if doubts else "medium",
                  corrected_text=corrected_text, corrections=corrections,
                  scene_description=req.scene_description,
                  output_cards=build_output_cards(CARDS.get(scene, {}), data),
                  evidence=["input:text", *evidence],
                  timing_ms=round((time.perf_counter() - start) * 1000))
    return {"understanding": result,
            "asr": {"mandarin": mandarin, "corrected_text": corrected_text,
                    "original_text": original, "corrections": corrections},
            "mode": mode, "error": None}


@app.post("/api/translate")
async def translate(req: TranslateInput, direction: Direction | None = None):
    start = time.perf_counter()
    direction = direction or req.direction or "wu2cmn"
    reverse = direction == "cmn2wu"
    original = req.text
    history, scene, cards, doubts, corr = prepare(req, reverse)
    work = corr["corrected_text"]
    value = translate_rules(work, reverse, req.style)
    mode, model = "rules", None
    phonetic_hints = _collect_phonetic_hints(original, corr)
    prompt = wu_llm.messages(work, history, scene, cards, direction, req.style, "",
                             correction=corr, scene_description=req.scene_description,
                             scene_config=CARDS.get(scene, {}), phonetic_hints=phonetic_hints)
    model, mode = await wu_llm.complete(prompt, wu_llm.Translation)
    corrected_text, corrections = (original, []) if reverse else merge_llm_corrections(original, corr, model)
    if corrected_text != work:
        work = corrected_text
        value = translate_rules(work, reverse, req.style)
    if model:
        candidate = safe_translation(work, model.translation, value)
        if reverse:
            # Small models sometimes just prefix 请问 to the Mandarin input.
            candidate = translate_rules(candidate, True, req.style)
        value = candidate
    elif doubts:
        value = work
    if not reverse:
        value = mandarin_wording(value)
    note = "礼貌表达，适合向陌生人询问或提出请求。" if req.style == "polite" else "日常口语，适合熟人交流。"
    if doubts:
        note = "原话有不确定的词，请确认后再翻译。"
    t_data = entities(work, history, scene)
    t_rule_terms = rule_dialect_terms(cards, corrections)
    t_dialect_terms, t_conflicts = validate_dialect_terms(
        getattr(model, "dialect_terms", None) if model is not None else None,
        work=work, original=original, rule_terms=t_rule_terms, corrections=corrections,
    )
    t_clar = evaluate_clarification(
        text=work, history=history, scene=scene, config=CARDS.get(scene, {}),
        doubts=doubts, clarifications=_clarifications(req, doubts, work, scene) if doubts else [],
        corrections=corrections, entities=t_data, confirmed=bool(req.confirmed),
        extra_issues=t_conflicts,
    )
    if re.search(r"[？?]|吗|什么|哪|怎么|几|多少|是否|有没有|哪能|啥", work or ""):
        # 我要说的本身就是一句追问/提问（如“您说的是哪种药？”），不应因缺少药名被 gate 掉
        t_clar["issues"] = [i for i in t_clar.get("issues") or [] if i.get("type") != "missing_field"]
        if not t_clar["issues"]:
            t_clar["state"] = "CONFIRMED" if req.confirmed else "UNDERSTOOD"
            t_clar["requires_confirmation"] = False
            t_clar["warnings"] = []
            t_clar["actions"] = [a for a in t_clar.get("actions") or [] if a.get("type") != "follow_up"]
    response = {"direction": direction, "text": original, "translation": value,
                "corrected_text": corrected_text, "corrections": corrections,
                "mode": mode, "needs_confirmation": bool(doubts), "error": None,
                "clarification": t_clar, "dialect_terms": t_dialect_terms,
                "evidence": ["input:text", *[e["evidence"][0] for e in cards]],
                "confidence": "low" if doubts else "medium"}
    if reverse:
        response["generation"] = {"wu_text": value, "style": req.style, "note": note}
    else:
        response["asr"] = {"mandarin": value, "corrected_text": corrected_text,
                           "original_text": original, "corrections": corrections}
    return response
