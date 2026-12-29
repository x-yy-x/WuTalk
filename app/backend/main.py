# -*- coding: utf-8 -*-
"""WuTalk 应用后端（成员 C）：FastAPI 编排 + SQLite + 静态前端，端口 8000。

启动（默认演示/离线模式，不依赖 A 的模型文件）:
    .venv\\Scripts\\python.exe -m uvicorn app.backend.main:app --host 127.0.0.1 --port 8000

环境变量:
    WUTALK_APP_MODE        mock（默认，演示模式）| live（调用 A/B 的真实服务）
    WUTALK_DB_PATH         SQLite 文件（默认 app/backend/runtime/wutalk.db）
    WUTALK_RUNTIME_DIR     运行期目录，保存上传音频（默认 app/backend/runtime）
    WUTALK_ASR_URL         默认 http://127.0.0.1:8001
    WUTALK_UNDERSTAND_URL  默认 http://127.0.0.1:8003
    WUTALK_TTS_URL         默认 http://127.0.0.1:8002
    WUTALK_ASR_TIMEOUT     默认 30 秒
    WUTALK_B_TIMEOUT       默认 10 秒（理解/翻译）
    WUTALK_TTS_TIMEOUT     默认 65 秒
    WUTALK_MAX_AUDIO_MB    默认 20 MB

接口一览（详见 docs/API_SCHEMA.md 与 app/README.md）:
    GET  /api/health
    POST /api/dialogue/turn        录音/上传/文字 -> asr + understanding + generation
    POST /api/tts, GET /api/tts/files/{name}
    GET  /api/history?session_id=, DELETE /api/history/{session_id}
    GET|POST /api/favorites, DELETE /api/favorites/{id}
    POST /api/feedback
    GET  /api/lexicon, GET /api/lexicon/{term}
    GET  /api/scenarios
    GET  /api/media/{turn_id}      该轮上传/录制的原始音频
"""
from __future__ import annotations

import base64
import binascii
import csv
import hashlib
import json
import logging
import mimetypes
import os
import re
import threading
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import bailian_ast
from .db import Database, utc_now
from .session_state import apply_field_answers, update_state_from_turn
from .providers import ProviderError, build_provider

logger = logging.getLogger("wutalk.app")

BACKEND_DIR = Path(__file__).resolve().parent
ROOT = BACKEND_DIR.parents[1]
FRONTEND_DIR = ROOT / "app" / "frontend"
DATA_DIR = ROOT / "data"

MAX_TEXT = 500
SPEAKER_ALIASES = {
    "other": "other", "wu": "other", "counterpart": "other", "对方": "other",
    "me": "me", "mandarin": "me", "self": "me", "我": "me",
}
AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".webm", ".ogg", ".flac", ".mp4", ".aac", ".opus", ".amr", ".wma"}
TTS_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
ID_RE = re.compile(r"[A-Za-z0-9_]{1,64}")


@dataclass
class Settings:
    mode: str = "mock"
    db_path: Path = BACKEND_DIR / "runtime" / "wutalk.db"
    runtime_dir: Path = BACKEND_DIR / "runtime"
    frontend_dir: Path = FRONTEND_DIR
    asr_url: str = "http://127.0.0.1:8001"
    b_url: str = "http://127.0.0.1:8003"
    tts_url: str = "http://127.0.0.1:8002"
    asr_timeout: float = 30.0
    b_timeout: float = 10.0
    tts_timeout: float = 65.0
    max_audio_mb: float = 20.0
    lexicon_path: Path = DATA_DIR / "lexicon" / "shanghai.csv"

    @classmethod
    def from_env(cls) -> "Settings":
        runtime = Path(os.environ.get("WUTALK_RUNTIME_DIR") or (BACKEND_DIR / "runtime"))
        mode = (os.environ.get("WUTALK_APP_MODE") or "mock").strip().lower()
        if mode not in ("mock", "live"):
            raise RuntimeError(f"WUTALK_APP_MODE 只能是 mock 或 live，当前为 {mode!r}")

        def num(name: str, default: float) -> float:
            raw = os.environ.get(name)
            if raw is None or raw.strip() == "":
                return default
            try:
                return float(raw)
            except ValueError:
                logger.warning("环境变量 %s=%r 不是数字，使用默认值 %s", name, raw, default)
                return default

        return cls(
            mode=mode,
            runtime_dir=runtime,
            db_path=Path(os.environ.get("WUTALK_DB_PATH") or (runtime / "wutalk.db")),
            frontend_dir=Path(os.environ.get("WUTALK_FRONTEND_DIR") or FRONTEND_DIR),
            asr_url=os.environ.get("WUTALK_ASR_URL") or "http://127.0.0.1:8001",
            b_url=os.environ.get("WUTALK_UNDERSTAND_URL") or "http://127.0.0.1:8003",
            tts_url=os.environ.get("WUTALK_TTS_URL") or "http://127.0.0.1:8002",
            asr_timeout=num("WUTALK_ASR_TIMEOUT", 30.0),
            b_timeout=num("WUTALK_B_TIMEOUT", 10.0),
            tts_timeout=num("WUTALK_TTS_TIMEOUT", 65.0),
            max_audio_mb=num("WUTALK_MAX_AUDIO_MB", 20.0),
            lexicon_path=Path(os.environ.get("WUTALK_LEXICON_PATH")
                              or (DATA_DIR / "lexicon" / "shanghai.csv")),
        )


# ------------------------------------------------------------------ helpers
def _json_error(code: str, message: str, status: int = 400) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def _tts_error(code: str, message: str, status: int = 400) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"tts_audio_url": None, "timing_ms": None, "duration_s": None,
                 "error": {"code": code, "message": message}},
    )


def _is_question_like(text: str) -> bool:
    return bool(re.search(r"[？?]|吗|什么|哪|怎么|几|多少|是否|有没有|哪能|啥", text or ""))


def _clean_spans(value: Any) -> list[dict]:
    """把 ASR 返回的 low_conf_spans 收敛成 B 的 Span 结构（term / confidence）。"""
    if not isinstance(value, list):
        return []
    spans: list[dict] = []
    for item in value[:20]:
        if not isinstance(item, dict):
            continue
        term = str(item.get("term") or "").strip()
        if not term:
            continue
        span: dict[str, Any] = {"term": term[:200]}
        conf = item.get("confidence")
        if isinstance(conf, (int, float)) and not isinstance(conf, bool):
            span["confidence"] = float(conf)
        spans.append(span)
    return spans


_LEXICON_FIELDS = [
    "term", "meaning", "reading", "example", "scene", "confusable",
    "reading_source", "reading_confidence",
]


def _load_lexicon(path: Path | None = None) -> dict[str, dict]:
    path = Path(path or (DATA_DIR / "lexicon" / "shanghai.csv"))
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {row["term"]: row for row in csv.DictReader(f) if row.get("term")}


def _write_lexicon(path: Path, lexicon: dict[str, dict]) -> None:
    """Atomically persist shanghai.csv in its original column order/BOM."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=_LEXICON_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in lexicon.values():
            writer.writerow({k: str(row.get(k, "") if row.get(k) is not None else "")
                             for k in _LEXICON_FIELDS})
    os.replace(tmp, path)


def _find_lexicon_key(lexicon: dict[str, dict], term: str) -> str | None:
    term = (term or "").strip()
    if not term:
        return None
    if term in lexicon:
        return term
    key = re.sub(r"\s+", "", term).lower()
    for candidate in lexicon:
        if re.sub(r"\s+", "", candidate).lower() == key:
            return candidate
    return None


def _build_lexicon_row(body: Any, existing: dict | None = None) -> dict:
    """Validate/clean a create/edit payload for shanghai.csv."""
    if not isinstance(body, dict):
        raise ValueError("请求体必须是一个 JSON 对象。")

    def pick(name: str, default: str = "") -> str:
        if name in body:
            value = body.get(name)
        elif existing is not None:
            value = existing.get(name, default)
        else:
            value = default
        if value is None:
            return ""
        return " ".join(str(value).strip().split())

    if existing is not None:
        term = str(existing.get("term") or "").strip()
        requested = pick("term")
        if requested and requested != term:
            raise ValueError("编辑时不能修改词条名；如需更名，请新增词条后删除旧词条。")
    else:
        term = pick("term")
        if not term:
            raise ValueError("词条不能为空。")
        if any(ch in term for ch in ("/", "\\")):
            raise ValueError("词条中不能包含斜杠。")
    if len(term) > 40:
        raise ValueError("词条不能超过 40 个字符。")

    raw = lambda name, default="": (body.get(name) if name in body else
                                    (existing.get(name, default) if existing is not None else default))
    fields = {"term": term}
    for name, label, maxlen, required, default in (
        ("meaning", "普通话释义", 160, True, ""),
        ("reading", "吴语罗马字读音", 120, True, ""),
        ("example", "例句", 240, False, ""),
        ("scene", "场景", 20, False, "日常"),
        ("confusable", "易混淆词", 80, False, ""),
        ("reading_source", "读音来源", 40, False, "manual"),
    ):
        value = raw(name, default)
        value = "" if value is None else " ".join(str(value).strip().split())
        if required and not value:
            raise ValueError(f"{label}不能为空。")
        if len(value) > maxlen:
            raise ValueError(f"{label}不能超过 {maxlen} 个字符。")
        fields[name] = value

    conf = str(raw("reading_confidence", "medium") or "medium").strip().lower()
    if conf not in {"high", "medium", "low"}:
        raise ValueError("读音置信度只能是 high / medium / low。")
    fields["reading_confidence"] = conf

    return fields


def _load_scenarios() -> dict:
    path = DATA_DIR / "scenarios" / "cards.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _lexicon_public(row: dict) -> dict:
    entry = dict(row)
    entry["evidence"] = [f"lexicon:{entry.get('term', '')}"]
    entry["confidence"] = "high"
    return entry


def _session_markdown(session: dict, turns: list[dict], exported_at: str) -> str:
    """把一个会话渲染成可读的 Markdown（导出 / 报告素材）。"""
    lines = [f"# WuTalk 对话记录：{session.get('title') or '新对话'}", "",
             f"- 会话 ID：`{session.get('id')}`",
             f"- 创建时间（UTC）：{session.get('created_at')}",
             *([f"- 会话场景：{session.get('scene_description')}"] if session.get('scene_description') else []),
             f"- 导出时间（UTC）：{exported_at}",
             f"- 轮次：{len(turns)}", ""]
    for i, t in enumerate(turns, 1):
        who = "🙋 我 · 普通话" if t.get("speaker") == "me" else "🧑‍🍳 对方 · 沪语"
        via = "音频" if t.get("input_type") == "audio" else "文字"
        lines += ["---", "", f"## {i}. {who}（{via}输入） · {t.get('created_at') or ''}", ""]
        text = t.get("text") or ""
        lines += [f"**原文**：{text}", ""]
        if t.get("corrected_text") and t["corrected_text"] != text:
            lines += [f"**纠正后**：{t['corrected_text']}", ""]
        asr = t.get("asr") or {}
        if asr.get("mandarin") and t.get("speaker") == "other":
            lines += [f"**普通话释义**：{asr['mandarin']}", ""]
        u = t.get("understanding")
        if u:
            lines += [f"**场景 / 意图**：{u.get('scene') or '—'} / {u.get('intent') or '—'}（置信度 {u.get('confidence') or '—'}）", ""]
            ent = u.get("entities") or {}
            bits = []
            if ent.get("food"):
                bits.append("菜品：" + "、".join(ent["food"]))
            if ent.get("materials"):
                bits.append("食材/材料：" + "、".join(ent["materials"]))
            if ent.get("quantity"):
                bits.append("数量：" + str(ent["quantity"]))
            if ent.get("price"):
                bits.append("价格：" + str(ent["price"]))
            if bits:
                lines += ["**关键信息**：" + "；".join(bits), ""]
            exps = u.get("explanations") or []
            if exps:
                lines += ["**方言词语**：" + "；".join(
                    f"{e.get('term')}（{e.get('meaning', '—')}，置信度 {e.get('confidence', '—')}）"
                    for e in exps), ""]
            if u.get("suggested_response"):
                lines += [f"**建议回应**：{u['suggested_response']}", ""]
            if u.get("needs_confirmation"):
                lines += ["**提示**：存在待确认内容，请先与对方确认。", ""]
        g = t.get("generation")
        if g:
            lines += ["### 沪语表达", "", f"> {g.get('wu_text') or ''}", ""]
            if g.get("note"):
                lines += [f"- 说明：{g['note']}"]
            if g.get("style"):
                lines += [f"- 语气：{g['style']}"]
            if g.get("confidence"):
                lines += [f"- 置信度：{g['confidence']}"]
            if g.get("evidence"):
                lines += [f"- 依据：{'、'.join(map(str, g['evidence']))}"]
            if g.get("needs_confirmation"):
                lines += ["- 提示：存在待确认内容，请先确认原话。"]
            if g.get("tts_audio_url"):
                lines += [f"- 沪语语音：{g['tts_audio_url']}"]
            lines += [""]
        err = t.get("error")
        if err:
            lines += [f"**错误**：{err.get('message') or err}", ""]
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------------------------------------------ app
def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    runtime_dir = Path(settings.runtime_dir)
    (runtime_dir / "uploads").mkdir(parents=True, exist_ok=True)
    db = Database(settings.db_path)
    provider = build_provider(settings)
    lexicon = _load_lexicon(settings.lexicon_path)
    lexicon_lock = threading.Lock()
    scenarios = _load_scenarios()

    async def refresh_lexicon_runtime() -> bool:
        """Clear local caches and ask B (HTTP live / in-process mock) to reload."""
        try:
            from . import phonetic
            phonetic.clear_lexicon_caches()
        except Exception:  # noqa: BLE001
            pass
        if settings.mode == "live":
            try:
                async with httpx.AsyncClient(trust_env=False,
                                             timeout=httpx.Timeout(3.0, connect=1.0)) as client:
                    resp = await client.post(settings.b_url.rstrip("/") + "/api/lexicon/reload")
                    return resp.status_code == 200
            except Exception:  # noqa: BLE001
                logger.warning("failed to notify B service to reload lexicon", exc_info=True)
                return False
        try:
            from .understanding_service import reload_lexicon_state
            reload_lexicon_state()
            return True
        except Exception:  # noqa: BLE001
            logger.warning("failed to reload in-process B lexicon", exc_info=True)
            return False

    @asynccontextmanager
    async def _lifespan(_app: FastAPI):
        yield
        await provider.aclose()
        db.close()

    app = FastAPI(
        title="WuTalk 沪语通 · 应用后端",
        version="1.0.0",
        description="成员 C：对话编排、历史/收藏/纠错持久化，并托管 Web 前端。默认演示模式（mock）。",
        lifespan=_lifespan,
    )
    app.state.settings = settings
    app.state.db = db
    app.state.provider = provider
    app.state.lexicon = lexicon
    app.state.scenarios = scenarios

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def _frontend_no_cache(request: Request, call_next):
        """避免浏览器缓存旧版 HTML/JS/CSS 导致新界面点不开。"""
        response = await call_next(request)
        path = request.url.path
        if path == "/" or path.endswith((".html", ".js", ".css")):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(_request: Request, _exc: RequestValidationError):
        return _json_error("BAD_REQUEST", "请求参数不合法。", 422)

    # ------------------------------------------------------------- health
    @app.get("/api/health")
    async def health(request: Request):
        state = request.app.state
        services = await state.provider.health()
        try:
            db_ok = state.db.ping()
        except Exception:  # noqa: BLE001
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "mode": state.settings.mode,
            "database": "ok" if db_ok else "error",
            "services": services,
            "time": utc_now(),
        }

    # ----------------------------------------------------------- dialogue
    @app.post("/api/dialogue/turn")
    async def dialogue_turn(request: Request):
        state = request.app.state
        s: Settings = state.settings
        db_: Database = state.db
        provider_ = state.provider

        content_type = (request.headers.get("content-type") or "").lower()
        audio: bytes | None = None
        audio_name: str | None = None
        audio_mime: str | None = None
        text = ""
        speaker_raw = "other"
        session_id: str | None = None
        style = "polite"
        scene_description: str | None = None
        scene_provided = False
        engine_raw = "local"

        if content_type.startswith("multipart/form-data"):
            try:
                form = await request.form()
            except Exception:  # noqa: BLE001
                return _json_error("BAD_REQUEST", "无法解析表单数据。", 400)
            upload = form.get("file")
            speaker_raw = str(form.get("speaker") or "other")
            session_id = str(form.get("session_id") or "").strip() or None
            style = str(form.get("style") or "polite").strip().lower()
            engine_raw = str(form.get("engine") or "local")
            text = str(form.get("text") or "").strip()
            if "scene_description" in form:
                scene_provided = True
                scene_description = str(form.get("scene_description") or "").strip() or None
            if upload is not None and not isinstance(upload, str):
                audio = await upload.read()
                audio_name = getattr(upload, "filename", None) or "audio.webm"
                audio_mime = getattr(upload, "content_type", None)
        else:
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                return _json_error("BAD_REQUEST", "请求体必须是 JSON 或 multipart/form-data。", 400)
            if not isinstance(body, dict):
                return _json_error("BAD_REQUEST", "JSON 请求体必须是一个对象。", 400)
            text = str(body.get("text") or "").strip()
            speaker_raw = str(body.get("speaker") or "other")
            session_id = str(body.get("session_id") or "").strip() or None
            style = str(body.get("style") or "polite").strip().lower()
            engine_raw = str(body.get("engine") or "local")
            if "scene_description" in body:
                scene_provided = True
                scene_description = str(body.get("scene_description") or "").strip() or None
            b64 = body.get("audio_base64")
            if isinstance(b64, str) and b64.strip():
                if b64.strip().startswith("data:") and "," in b64:
                    b64 = b64.split(",", 1)[1]
                try:
                    audio = base64.b64decode(b64)
                except (binascii.Error, ValueError):
                    return _json_error("BAD_AUDIO_BASE64", "audio_base64 不是合法的 base64 数据。", 400)
                audio_name = str(body.get("filename") or "audio.webm")
                audio_mime = str(body.get("audio_mime") or "")

        speaker = SPEAKER_ALIASES.get(speaker_raw.strip().lower())
        if speaker is None:
            return _json_error("BAD_SPEAKER", "speaker 只能是 other（对方/沪语使用者）或 me（我/普通话使用者）。", 422)
        if style not in ("casual", "polite"):
            return _json_error("BAD_STYLE", "style 只能是 casual 或 polite。", 422)
        engine_key = (engine_raw or "local").strip().lower()
        if engine_key in ("bailian", "bailian_ast", "ast", "cloud_ast", "dashscope"):
            engine = "bailian_ast"
        elif engine_key in ("local", "asr", "local_asr_llm", ""):
            engine = "local"
        else:
            return _json_error("BAD_ENGINE", "engine 只能是 local（本地 ASR+LLM）或 bailian_ast（百炼 AST）。", 422)
        if session_id is not None and len(session_id) > 64:
            return _json_error("BAD_SESSION_ID", "session_id 过长。", 422)
        if audio is not None:
            text = ""  # 有音频时以音频为准
        if audio is None and not text:
            return _json_error("EMPTY_INPUT", "请提供音频文件，或输入文字。", 400)
        if len(text) > MAX_TEXT:
            return _json_error("TEXT_TOO_LONG", f"文字不能超过 {MAX_TEXT} 个字符。", 422)
        if audio is not None:
            if len(audio) == 0:
                return _json_error("EMPTY_AUDIO", "上传的音频是空的。", 400)
            if len(audio) > s.max_audio_mb * 1024 * 1024:
                return _json_error("AUDIO_TOO_LARGE", f"音频不能超过 {s.max_audio_mb:g} MB。", 413)
        if scene_description is not None and len(scene_description) > 200:
            return _json_error("SCENE_TOO_LONG", "场景描述不能超过 200 个字符。", 422)
        existing_session = db_.get_session(session_id) if session_id is not None else None
        if session_id is not None and existing_session is None:
            return _json_error("SESSION_NOT_FOUND", "会话不存在，可能已被删除。", 404)
        if scene_provided:
            effective_scene = scene_description
        elif existing_session is not None:
            effective_scene = existing_session.get("scene_description")
        else:
            effective_scene = None

        request_id = uuid.uuid4().hex
        input_type = "audio" if audio is not None else "text"
        envelope: dict[str, Any] = {
            "request_id": request_id, "input_type": input_type, "speaker": speaker,
            "session_id": session_id, "turn_id": None, "text": text or None,
            "asr": None, "understanding": None, "generation": None, "error": None, "mode": None,
            "engine": "local",
        }
        history = db_.recent_texts(session_id, 4) if session_id else []

        asr: dict | None = None
        understanding: dict | None = None
        generation: dict | None = None
        error: dict | None = None
        mode: str | None = None

        # 1) 有音频：按前端开关选择百炼 AST 或本地 ASR（仅“对方说沪语”支持 AST）
        engine_used = "local"
        ast_translation: str | None = None
        ast_transcript: str | None = None
        if audio is not None:
            if speaker == "other" and engine == "bailian_ast":
                try:
                    ast_res = await bailian_ast.translate_audio(
                        audio, audio_name or "audio.wav", audio_mime)
                except bailian_ast.BailianAstError as exc:
                    envelope["error"] = exc.to_dict()
                    envelope["engine"] = "bailian_ast"
                    logger.info("turn %s Bailian AST failed: %s", request_id, exc.code)
                    return JSONResponse(status_code=200, content=envelope)
                ast_transcript = str(ast_res.get("transcript") or "").strip()
                ast_translation = str(ast_res.get("translation") or "").strip()
                if not ast_transcript and not ast_translation:
                    envelope["error"] = {
                        "code": "AST_EMPTY_RESULT",
                        "message": "百炼 AST 没有返回有效结果，请重试或切回本地链路。",
                        "stage": "ast",
                    }
                    envelope["engine"] = "bailian_ast"
                    return JSONResponse(status_code=200, content=envelope)
                engine_used = "bailian_ast"
                text = ast_transcript or ast_translation
                asr = {
                    "dialect_text": ast_transcript,
                    "normalized_text": ast_transcript,
                    "mandarin": ast_translation or ast_transcript,
                    "language": None,
                    "confidence": None,
                    "low_conf_spans": [],
                    "duration_s": None,
                    "timing_ms": ast_res.get("timing_ms"),
                    "rtf": None,
                    "tokens": [],
                    "acoustic_candidates": [],
                    "source": "bailian_ast",
                    "ast_model": ast_res.get("model"),
                    "ast_transcript": ast_transcript,
                    "ast_translation": ast_translation or ast_transcript,
                    "corrected_text": ast_transcript or ast_translation,
                    "corrections": [],
                }
            else:
                try:
                    asr = await provider_.asr(audio_name or "audio.wav", audio)
                except ProviderError as exc:
                    envelope["error"] = exc.to_dict()
                    logger.info("turn %s ASR failed: %s", request_id, exc.code)
                    return JSONResponse(status_code=200, content=envelope)
                if isinstance(asr, dict):
                    asr.setdefault("source", "local_asr_llm")
                text = str(asr.get("dialect_text") or asr.get("corrected_text")
                           or asr.get("mandarin") or "").strip()
                if not text:
                    envelope["asr"] = asr
                    envelope["error"] = {
                        "code": "ASR_EMPTY_TRANSCRIPT",
                        "message": "没有识别出语音内容，请靠近麦克风重试，或改用文字输入。",
                        "stage": "asr",
                    }
                    return JSONResponse(status_code=200, content=envelope)
        envelope["engine"] = engine_used
        envelope["text"] = text
        spans = _clean_spans(asr.get("low_conf_spans")) if isinstance(asr, dict) else []

        hotwords = db_.personal_corrections()

        if speaker == "other":
            if engine_used == "bailian_ast":
                # 纯百炼 AST 对照模式：不调用本地 B / DeepSeek / 规则层，只呈现转写与普通话译文。
                understanding = None
                mode = "bailian_ast"
                if isinstance(asr, dict):
                    asr["corrected_text"] = text
                    asr["corrections"] = []
                    asr["mandarin"] = ast_translation or ast_transcript or ""
            else:
                # 2a) 对方（沪语使用者）：B 的理解 -> understanding（内含普通话释义、词条、建议回复）
                try:
                    result = await provider_.understand(
                        text, history, spans, hotwords=hotwords,
                        scene_description=effective_scene,
                        acoustic_candidates=(asr.get("acoustic_candidates")
                                             if isinstance(asr, dict) else None),
                    )
                    understanding = result["understanding"]
                    mode = result.get("mode")
                    mandarin = result.get("mandarin")
                    corrected = result.get("corrected_text")
                    corrections = result.get("corrections") or []
                    original_text = text
                    if asr is None:
                        # 文字输入的沪语：补一个轻量 asr 块，前端与接口消费者可以统一读取普通话释义
                        asr = {
                            "dialect_text": original_text, "normalized_text": original_text,
                            "mandarin": mandarin or "", "language": None, "confidence": None,
                            "low_conf_spans": [], "timing_ms": None, "source": "text_input",
                        }
                    elif mandarin:
                        # 按 B 的接入说明：把 B 返回的 asr.mandarin 合并进已有 ASR 对象
                        asr["mandarin"] = mandarin
                    asr["corrected_text"] = corrected or original_text
                    asr["corrections"] = corrections
                    if corrected and corrected != original_text:
                        text = corrected  # 以语境纠错后的文本作为本轮正式文本（原句保留在 asr.dialect_text）
                except ProviderError as exc:
                    error = exc.to_dict()
        else:
            # 2b) 我（普通话使用者）：B 的翻译 cmn2wu -> generation.wu_text（稍后由 /api/tts 合成沪语音频）
            try:
                result = await provider_.translate(text, "cmn2wu", style, history, spans, hotwords=hotwords,
                                                    scene_description=effective_scene)
                gen_src = result.get("generation") if isinstance(result.get("generation"), dict) else {}
                wu_text = str(gen_src.get("wu_text") or result.get("translation") or "").strip()
                if not wu_text:
                    raise ProviderError("TRANSLATE_EMPTY", "翻译服务返回了空的沪语表达。", "generation")
                generation = {
                    "wu_text": wu_text,
                    "style": gen_src.get("style") or style,
                    "note": gen_src.get("note") or "",
                    "tts_audio_url": None,
                    "needs_confirmation": bool(result.get("needs_confirmation")),
                    "confidence": result.get("confidence"),
                    "evidence": result.get("evidence") or [],
                    "mode": result.get("mode") or mode,
                    "clarification": result.get("clarification"),
                    "reference_only": bool(
                        isinstance(result.get("clarification"), dict)
                        and result["clarification"].get("strict")
                        and result["clarification"].get("requires_confirmation")
                        and not _is_question_like(text)
                    ),
                }
                mode = result.get("mode") or mode
            except ProviderError as exc:
                error = exc.to_dict()

        # 3) 落库（新建会话或续写）
        if session_id is None:
            session_id = db_.create_session(scene_description=scene_description if scene_provided else None)["id"]
        elif scene_provided:
            db_.update_session_scene(session_id, scene_description)
        turn_id = "t_" + uuid.uuid4().hex[:16]
        audio_file: str | None = None
        saved_mime: str | None = None
        if audio is not None:
            suffix = Path(audio_name or "").suffix.lower()
            if suffix not in AUDIO_SUFFIXES:
                suffix = ".bin"
            audio_file = f"{turn_id}{suffix}"
            try:
                (runtime_dir / "uploads" / audio_file).write_bytes(audio)
                saved_mime = (audio_mime or "").strip() or None
            except OSError:
                logger.exception("failed to save uploaded audio for %s", turn_id)
                audio_file = None
        try:
            turn = db_.add_turn(
                turn_id=turn_id, session_id=session_id, speaker=speaker, input_type=input_type,
                text=text, asr=asr, understanding=understanding, generation=generation,
                error=error, mode=mode, audio_file=audio_file, audio_mime=saved_mime,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("failed to persist turn")
            return _json_error("DB_ERROR", f"保存对话失败：{exc}", 500)

        existing_state = None
        try:
            existing_state = db_.get_session_state(session_id)
        except Exception:  # noqa: BLE001
            existing_state = None
        communication_state = update_state_from_turn(
            existing_state, understanding=understanding, turn_id=turn["id"],
            speaker=speaker, text=text,
        )
        try:
            db_.set_session_state(session_id, communication_state)
        except Exception:  # noqa: BLE001
            logger.exception("failed to persist communication state for %s", session_id)

        response = dict(envelope)
        response.update({
            "session_id": session_id, "turn_id": turn["id"], "seq": turn["seq"],
            "created_at": turn["created_at"], "text": text, "asr": asr,
            "understanding": understanding, "generation": generation, "error": error,
            "mode": mode, "engine": engine_used, "input_audio_url": turn.get("input_audio_url"),
            "scene_description": effective_scene,
            "communication_state": communication_state,
        })
        logger.info(
            "turn %s saved (session=%s speaker=%s error=%s)", turn["id"], session_id, speaker,
            (error or {}).get("code"),
        )
        return JSONResponse(status_code=200, content=response)

    # ---------------------------------------------------------- translate
    @app.post("/api/translate")
    async def translate_proxy(request: Request):
        """独立翻译接口（不写入会话历史），供“普→沪表达”工具与接口调用方使用。"""
        state = request.app.state
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _json_error("BAD_REQUEST", "请求体必须是 JSON。", 400)
        if not isinstance(body, dict):
            return _json_error("BAD_REQUEST", "JSON 请求体必须是一个对象。", 400)
        text = str(body.get("text") or "").strip()
        direction = str(body.get("direction") or "wu2cmn").strip().lower()
        style = str(body.get("style") or "casual").strip().lower()
        if not text:
            return _json_error("EMPTY_TEXT", "text 不能为空。", 400)
        if len(text) > MAX_TEXT:
            return _json_error("TEXT_TOO_LONG", f"文字不能超过 {MAX_TEXT} 个字符。", 422)
        if direction not in ("wu2cmn", "cmn2wu"):
            return _json_error("BAD_DIRECTION", "direction 只能是 wu2cmn 或 cmn2wu。", 422)
        if style not in ("casual", "polite"):
            return _json_error("BAD_STYLE", "style 只能是 casual 或 polite。", 422)
        history: list[str] = []
        context = body.get("context")
        if isinstance(context, dict) and isinstance(context.get("history"), list):
            for item in context["history"][-4:]:
                if isinstance(item, str):
                    history.append(item[-300:])
                elif isinstance(item, dict) and isinstance(item.get("text"), str):
                    history.append(item["text"][-300:])
        spans = _clean_spans(body.get("low_conf_spans"))
        scene_desc = body.get("scene_description")
        scene_desc = str(scene_desc).strip()[:200] if scene_desc else None
        try:
            data = await state.provider.translate(text, direction, style, history, spans,
                                                 scene_description=scene_desc)
        except ProviderError as exc:
            status = 504 if "TIMEOUT" in exc.code else 502
            return JSONResponse(status_code=status, content={"error": exc.to_dict()})
        return JSONResponse(status_code=200, content=data)

    # -------------------------------------------------------------- TTS
    @app.post("/api/tts")
    async def synthesize(request: Request):
        state = request.app.state
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _tts_error("BAD_REQUEST", "请求体必须是 JSON。", 400)
        if not isinstance(body, dict):
            return _tts_error("BAD_REQUEST", "JSON 请求体必须是一个对象。", 400)
        text = str(body.get("wu_text") or body.get("text") or "").strip()
        style = str(body.get("style") or "casual").strip().lower()
        turn_id = str(body.get("turn_id") or "").strip() or None
        if not text:
            return _tts_error("EMPTY_TEXT", "wu_text 不能为空。", 400)
        if len(text) > MAX_TEXT:
            return _tts_error("TEXT_TOO_LONG", f"文字不能超过 {MAX_TEXT} 个字符。", 422)
        if style not in ("casual", "polite"):
            return _tts_error("BAD_STYLE", "style 只能是 casual 或 polite。", 422)
        # 相同的（语气, 文本）只真正合成一次；音频地址持久化在 SQLite 里跨重启复用。
        cache_key = hashlib.sha256(f"{style}\n{text}".encode("utf-8")).hexdigest()
        cached = state.db.get_tts_cache(cache_key)
        from_cache = bool(cached and cached.get("tts_audio_url"))
        if from_cache:
            result = cached
        else:
            try:
                result = await state.provider.tts(text, style)
            except ProviderError as exc:
                status = 504 if "TIMEOUT" in exc.code else 503
                return _tts_error(exc.code, exc.message, status)
            try:
                state.db.put_tts_cache(cache_key, text, style, result)
            except Exception:  # noqa: BLE001 - 缓存写失败不影响本次合成结果
                logger.exception("failed to store TTS cache")
        if turn_id:
            turn = state.db.get_turn(turn_id)
            if turn and isinstance(turn.get("generation"), dict):
                state.db.update_turn_tts(
                    turn_id, result["tts_audio_url"], result.get("duration_s"), result.get("timing_ms")
                )
        content = {
            "tts_audio_url": result["tts_audio_url"], "timing_ms": result.get("timing_ms"),
            "duration_s": result.get("duration_s"), "error": None, "cached": from_cache,
        }
        if result.get("mock"):
            content["mock"] = True
            content["note"] = result.get("note")
        return content

    @app.get("/api/tts/files/{name}")
    async def tts_file(name: str, request: Request):
        if not TTS_NAME_RE.fullmatch(name) or ".." in name:
            return _json_error("BAD_NAME", "非法的文件名。", 400)
        try:
            content, media = await request.app.state.provider.tts_file(name)
        except FileNotFoundError:
            return _json_error("NOT_FOUND", "音频文件不存在。", 404)
        except ProviderError as exc:
            return _json_error(exc.code, exc.message, 503)
        media_type = (media or "audio/wav").split(";")[0].strip() or "audio/wav"
        return Response(
            content=content, media_type=media_type,
            headers={"Content-Disposition": f'inline; filename="{name}"'},
        )

    @app.get("/api/media/{turn_id}")
    async def input_media(turn_id: str, request: Request):
        if not ID_RE.fullmatch(turn_id):
            return _json_error("BAD_ID", "非法的轮次 ID。", 400)
        state = request.app.state
        info = state.db.get_turn_audio(turn_id)
        if not info:
            return _json_error("NOT_FOUND", "该轮次没有保存的原始音频。", 404)
        audio_file, audio_mime = info
        uploads = (Path(state.settings.runtime_dir) / "uploads").resolve()
        path = (uploads / audio_file).resolve()
        try:
            path.relative_to(uploads)
        except ValueError:
            return _json_error("BAD_PATH", "非法的音频路径。", 400)
        if not path.is_file():
            return _json_error("NOT_FOUND", "原始音频文件不存在。", 404)
        media_type = audio_mime or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        return FileResponse(path, media_type=media_type)

    # ---------------------------------------------------------- history
    @app.get("/api/history")
    async def history(request: Request, session_id: str | None = None, q: str = ""):
        state = request.app.state
        session_id = (session_id or "").strip() or None
        if session_id:
            session = state.db.get_session(session_id)
            if session is None:
                return _json_error("SESSION_NOT_FOUND", "会话不存在。", 404)
            session = dict(session)
            session["communication_state"] = state.db.get_session_state(session_id)
            return {"session": session, "turns": state.db.get_turns(session_id)}
        q = (q or "").strip()[:100]
        return {"sessions": state.db.list_sessions(q or None), "q": q}

    @app.get("/api/history/{session_id}/state")
    async def session_state_get(session_id: str, request: Request):
        state = request.app.state
        if state.db.get_session(session_id) is None:
            return _json_error("SESSION_NOT_FOUND", "会话不存在。", 404)
        return {"session_id": session_id,
                "communication_state": state.db.get_session_state(session_id)}

    @app.get("/api/history/{session_id}/export")
    async def history_export(session_id: str, request: Request, format: str = "md"):
        fmt = (format or "md").strip().lower()
        if fmt == "markdown":
            fmt = "md"
        if fmt not in ("md", "json"):
            return _json_error("BAD_FORMAT", "format 只能是 md 或 json。", 422)
        state = request.app.state
        session = state.db.get_session(session_id)
        if session is None:
            return _json_error("SESSION_NOT_FOUND", "会话不存在。", 404)
        turns = state.db.get_turns(session_id)
        now = utc_now()
        if fmt == "json":
            payload = {"exported_at": now, "session": session, "turns": turns}
            return JSONResponse(content=payload, headers={
                "Content-Disposition": f'attachment; filename="wutalk-{session_id}.json"'})
        md = _session_markdown(session, turns, now)
        return Response(content=md, media_type="text/markdown; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="wutalk-{session_id}.md"'})

    @app.post("/api/history/{session_id}/scene")
    async def session_scene(session_id: str, request: Request):
        """设置/清除当前会话的场景描述（供前端在会话开始前自选或自定义）。"""
        state = request.app.state
        if state.db.get_session(session_id) is None:
            return _json_error("SESSION_NOT_FOUND", "会话不存在。", 404)
        try:
            body = await request.json()
        except Exception as e:  # noqa: BLE001
            return _json_error("BAD_REQUEST", f"请求体必须是 JSON：{e}", 400)
        if not isinstance(body, dict):
            return _json_error("BAD_REQUEST", "JSON 请求体必须是一个对象。", 400)
        scene = body.get("scene_description")
        if scene is not None:
            scene = str(scene).strip() or None
            if scene is not None and len(scene) > 200:
                return _json_error("SCENE_TOO_LONG", "场景描述不能超过 200 个字符。", 422)
        session = state.db.update_session_scene(session_id, scene)
        return {"ok": True, "session": session}

    @app.post("/api/summary")
    async def session_summary(request: Request):
        """UC-06：基于会话最近轮次生成摘要 / 待办 / 关键事实 / 材料清单（带轮次依据）。"""
        state = request.app.state
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _json_error("BAD_REQUEST", "请求体必须是 JSON。", 400)
        if not isinstance(body, dict):
            return _json_error("BAD_REQUEST", "JSON 请求体必须是一个对象。", 400)
        session_id = str(body.get("session_id") or "").strip()
        if not session_id:
            return _json_error("MISSING_SESSION_ID", "缺少 session_id。", 422)
        if state.db.get_session(session_id) is None:
            return _json_error("SESSION_NOT_FOUND", "会话不存在。", 404)
        turns = state.db.get_turns(session_id)
        if not turns:
            return _json_error("EMPTY_SESSION", "当前会话还没有内容。", 400)
        payload_turns: list[dict] = []
        for t in turns[-12:]:
            text = str(t.get("corrected_text") or t.get("text") or "").strip()
            if not text:
                continue
            # 只把用户原话（纠正后的转写优先）交给摘要模块；不传 LLM 释义，避免把模型转述当事实。
            item: dict[str, Any] = {"id": t["id"], "speaker": t.get("speaker") or "other", "text": text[:400]}
            payload_turns.append(item)
        if not payload_turns:
            return _json_error("EMPTY_SESSION", "当前会话没有可整理的文本。", 400)
        try:
            data = await state.provider.summarize(payload_turns)
        except ProviderError as exc:
            status = 504 if "TIMEOUT" in exc.code else 502
            return JSONResponse(status_code=status, content={"summary": None, "error": exc.to_dict()})
        summary_data = data.get("summary") if isinstance(data, dict) else None
        if not isinstance(summary_data, dict):
            return JSONResponse(status_code=502, content={"summary": None, "error": {
                "code": "SUMMARY_BAD_RESPONSE", "message": "摘要服务没有返回有效结果。", "stage": "summary"}})
        return {"session_id": session_id, "summary": summary_data, "mode": data.get("mode"),
                "turns_used": data.get("turns_used"), "timing_ms": data.get("timing_ms"), "error": None}

    @app.post("/api/history/{session_id}/undo")
    async def history_undo(session_id: str, request: Request):
        """撤回当前会话最近一条消息（删除 last turn + 更新沟通状态）。"""
        state = request.app.state
        if state.db.get_session(session_id) is None:
            return _json_error("SESSION_NOT_FOUND", "会话不存在。", 404)
        removed = state.db.undo_last_turn(session_id)
        if removed is None:
            return _json_error("NOTHING_TO_UNDO", "当前会话没有可撤回的消息。", 409)
        audio_file = removed.get("audio_file")
        if audio_file:
            uploads = (Path(state.settings.runtime_dir) / "uploads").resolve()
            try:
                target = (uploads / audio_file).resolve()
                target.relative_to(uploads)
                target.unlink(missing_ok=True)
            except (OSError, ValueError):
                logger.warning("could not remove uploaded file %s", audio_file)
        remaining_turns = state.db.get_turns(session_id)
        comm_state = None
        for t in remaining_turns:
            comm_state = update_state_from_turn(
                comm_state, understanding=t.get("understanding"), turn_id=t["id"],
                speaker=t["speaker"], text=t.get("corrected_text") or t.get("text") or "",
            )
        if remaining_turns:
            state.db.set_session_state(session_id, comm_state)
        else:
            state.db.set_session_state(session_id, None)
        return {"ok": True, "session_id": session_id,
                "removed_turn_id": removed["turn"]["id"],
                "removed_turn": removed["turn"],
                "turns_remaining": removed["remaining"],
                "communication_state": comm_state}

    @app.delete("/api/history/{session_id}")
    async def history_delete(session_id: str, request: Request):
        state = request.app.state
        files = state.db.session_audio_files(session_id)
        ok = state.db.delete_session(session_id)
        if not ok:
            return _json_error("SESSION_NOT_FOUND", "会话不存在。", 404)
        uploads = (Path(state.settings.runtime_dir) / "uploads").resolve()
        for fname in files:
            try:
                target = (uploads / fname).resolve()
                target.relative_to(uploads)
                target.unlink(missing_ok=True)
            except (OSError, ValueError):
                logger.warning("could not remove uploaded file %s", fname)
        return {"ok": True}

    # --------------------------------------------------------- favorites
    @app.get("/api/favorites")
    async def favorites_list(request: Request):
        return {"favorites": request.app.state.db.list_favorites()}

    @app.post("/api/favorites")
    async def favorites_add(request: Request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _json_error("BAD_REQUEST", "请求体必须是 JSON。", 400)
        if not isinstance(body, dict):
            return _json_error("BAD_REQUEST", "JSON 请求体必须是一个对象。", 400)
        term = str(body.get("term") or "").strip()
        if not term:
            return _json_error("EMPTY_TERM", "term 不能为空。", 400)
        if len(term) > 100:
            return _json_error("TERM_TOO_LONG", "term 过长。", 422)
        favorite, created = request.app.state.db.add_favorite(body)
        return JSONResponse(
            status_code=201 if created else 200,
            content={"favorite": favorite, "created": created},
        )

    @app.delete("/api/favorites/{favorite_id}")
    async def favorites_delete(favorite_id: int, request: Request):
        if request.app.state.db.delete_favorite(favorite_id):
            return {"ok": True}
        return _json_error("FAVORITE_NOT_FOUND", "收藏不存在。", 404)

    # ---------------------------------------------------------- feedback
    @app.post("/api/feedback")
    async def feedback(request: Request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _json_error("BAD_REQUEST", "请求体必须是 JSON。", 400)
        if not isinstance(body, dict):
            return _json_error("BAD_REQUEST", "JSON 请求体必须是一个对象。", 400)
        turn_id = str(body.get("turn_id") or body.get("utt_id") or "").strip() or None
        before = str(body.get("before") or "").strip()
        after = str(body.get("after") or "").strip()
        if not turn_id:
            return _json_error("MISSING_UTT_ID", "缺少 turn_id / utt_id。", 422)
        if not after:
            return _json_error("EMPTY_CORRECTION", "纠错后的文本不能为空。", 400)
        if len(after) > 2000 or len(before) > 2000:
            return _json_error("TEXT_TOO_LONG", "文本不能超过 2000 个字符。", 422)
        state = request.app.state
        if state.db.get_turn(turn_id) is None:
            return _json_error("TURN_NOT_FOUND", "对应轮次不存在。", 404)
        record = state.db.add_feedback(turn_id, before, after)
        return {"ok": True, "feedback_id": record["id"], "turn": state.db.get_turn(turn_id)}

    # ---------------------------------------------------------- lexicon
    # ------------------------------------------------- turn confirm / revise
    @app.post("/api/turns/{turn_id}/confirm")
    async def confirm_turn(turn_id: str, request: Request):
        """低置信确认 / 纠正当前轮：按修正后的文本重算理解/翻译并更新该轮。"""
        state = request.app.state
        db_: Database = state.db
        turn = db_.get_turn(turn_id)
        if turn is None:
            return _json_error("TURN_NOT_FOUND", "对应轮次不存在。", 404)
        if turn.get("speaker") != "other":
            return _json_error("NOT_SUPPORTED", "只有对方（沪语）轮次支持确认/重算理解。", 422)
        try:
            body = await request.json()
        except Exception as e:  # noqa: BLE001
            return _json_error("BAD_REQUEST", f"请求体必须是 JSON：{e}", 400)
        if not isinstance(body, dict):
            return _json_error("BAD_REQUEST", "JSON 请求体必须是一个对象。", 400)
        corrected_text = str(body.get("corrected_text") or "").strip()
        if not corrected_text:
            return _json_error("EMPTY_TEXT", "corrected_text 不能为空。", 422)
        if len(corrected_text) > MAX_TEXT:
            return _json_error("TEXT_TOO_LONG", f"文字不能超过 {MAX_TEXT} 个字符。", 422)
        field_answers = body.get("field_answers")
        if field_answers is not None and not isinstance(field_answers, dict):
            return _json_error("BAD_FIELD_ANSWERS", "field_answers 必须是对象。", 422)
        session = db_.get_session(turn["session_id"]) or {}
        history: list[str] = []
        for t in db_.get_turns(turn["session_id"]):
            if t.get("seq", 0) >= turn.get("seq", 0):
                break
            txt = str(t.get("corrected_text") or t.get("text") or "").strip()
            if txt:
                history.append(txt[-300:])
        history = history[-4:]
        try:
            result = await state.provider.understand(
                corrected_text, history, [],
                hotwords=db_.personal_corrections(),
                scene_description=session.get("scene_description"),
                confirmed=True,
            )
        except ProviderError as exc:
            status = 504 if "TIMEOUT" in exc.code else 502
            return JSONResponse(status_code=status, content={"error": exc.to_dict()})
        understanding = result["understanding"]
        mode = result.get("mode")
        final_text = str(result.get("corrected_text") or corrected_text).strip()
        asr = dict(turn.get("asr") or {})
        asr["corrected_text"] = final_text
        asr["mandarin"] = result.get("mandarin") or asr.get("mandarin") or ""
        asr["corrections"] = result.get("corrections") or asr.get("corrections") or []
        asr["low_conf_spans"] = []
        asr["confirmed"] = True
        prev_text = str(turn.get("text") or asr.get("dialect_text") or "")
        raw_text = str(asr.get("dialect_text") or "")
        if corrected_text != prev_text and corrected_text != raw_text:
            db_.add_feedback(turn_id, prev_text, corrected_text)
        # 会话级沟通状态：合并本轮重算结果；支持 field_answers 直接回填字段
        comm_state = update_state_from_turn(
            db_.get_session_state(turn["session_id"]),
            understanding=understanding, turn_id=turn_id, speaker="other", text=final_text,
        )
        if field_answers:
            answers = {}
            for field, val in list(field_answers.items())[:20]:
                field = str(field).strip()
                if not field:
                    continue
                if isinstance(val, list):
                    clean = [str(x).strip() for x in val if str(x).strip()][:10]
                else:
                    clean = str(val).strip()
                if not clean:
                    continue
                answers[field] = clean
                ent = understanding.get("entities")
                if isinstance(ent, dict):
                    ent[field] = clean
            if answers:
                comm_state = apply_field_answers(comm_state, turn_id, answers)
        db_.set_session_state(turn["session_id"], comm_state)
        updated = db_.update_turn_analysis(
            turn_id, text=final_text, asr=asr, understanding=understanding,
            generation=turn.get("generation"), error=None, mode=mode,
        )
        return {"ok": True, "turn": updated, "understanding": understanding,
                "asr": asr, "mode": mode, "error": None,
                "communication_state": comm_state}

    # ------------------------------------------------------- personal terms
    @app.get("/api/personal-terms")
    def personal_terms_list(request: Request):
        return {"terms": request.app.state.db.list_personal_terms()}

    @app.post("/api/personal-terms")
    async def personal_terms_add(request: Request):
        try:
            body = await request.json()
        except Exception as e:  # noqa: BLE001
            return _json_error("BAD_REQUEST", f"请求体必须是 JSON：{e}", 400)
        if not isinstance(body, dict):
            return _json_error("BAD_REQUEST", "JSON 请求体必须是一个对象。", 400)
        src = str(body.get("from") or body.get("source") or "").strip()
        dst = str(body.get("to") or body.get("target") or "").strip()
        if not src or not dst:
            return _json_error("EMPTY_TERM", "from 和 to 都不能为空。", 422)
        if src == dst:
            return _json_error("SAME_TERM", "from 和 to 不能相同。", 422)
        if len(src) > 12 or len(dst) > 12:
            return _json_error("TERM_TOO_LONG", "纠错词长度不能超过 12 个字符。", 422)
        term = request.app.state.db.add_personal_term(src, dst, source="manual")
        return {"ok": True, "term": term}

    @app.delete("/api/personal-terms/{term_id}")
    def personal_terms_delete(term_id: int, request: Request):
        if request.app.state.db.delete_personal_term(term_id):
            return {"ok": True}
        return _json_error("TERM_NOT_FOUND", "个人纠错词不存在。", 404)

    @app.get("/api/lexicon")
    async def lexicon_search(request: Request, q: str = "", limit: int = 50):
        limit = max(1, min(int(limit), 500))
        q_norm = q.strip().lower()
        rows = []
        for row in request.app.state.lexicon.values():
            if q_norm:
                hay = " ".join(str(row.get(k) or "") for k in
                               ("term", "meaning", "reading", "example", "scene", "confusable",
                                "reading_source", "reading_confidence")).lower()
                if q_norm not in hay:
                    continue
            rows.append(row)
        entries = [_lexicon_public(r) for r in rows[:limit]]
        return {"entries": entries, "total": len(rows), "q": q}

    @app.get("/api/lexicon/{term}")
    async def lexicon_entry(term: str, request: Request):
        key = _find_lexicon_key(request.app.state.lexicon, term)
        if key is None:
            return _json_error("LEXICON_NOT_FOUND", f"词典里没有收录「{term}」。", 404)
        entry = _lexicon_public(request.app.state.lexicon[key])
        return {"entry": entry, "favorited": request.app.state.db.is_favorite(entry["term"])}

    @app.post("/api/lexicon", status_code=201)
    async def lexicon_create(request: Request):
        state = request.app.state
        try:
            body = await request.json()
        except Exception as exc:  # noqa: BLE001
            return _json_error("BAD_REQUEST", f"请求体必须是 JSON：{exc}", 400)
        try:
            row = _build_lexicon_row(body)
        except ValueError as exc:
            return _json_error("BAD_LEXICON_ENTRY", str(exc), 422)
        with lexicon_lock:
            if _find_lexicon_key(state.lexicon, row["term"]) is not None:
                return _json_error("LEXICON_EXISTS", f"词条「{row['term']}」已存在。", 409)
            new_lexicon = dict(state.lexicon)
            new_lexicon[row["term"]] = row
            try:
                _write_lexicon(state.settings.lexicon_path, new_lexicon)
            except OSError as exc:
                logger.exception("failed to write lexicon")
                return _json_error("LEXICON_WRITE_FAILED", f"保存读音词典失败：{exc}", 500)
            state.lexicon = new_lexicon
        b_ok = await refresh_lexicon_runtime()
        return {"ok": True, "entry": _lexicon_public(row), "total": len(state.lexicon),
                "b_reloaded": b_ok}

    @app.put("/api/lexicon/{term}")
    async def lexicon_update(term: str, request: Request):
        state = request.app.state
        try:
            body = await request.json()
        except Exception as exc:  # noqa: BLE001
            return _json_error("BAD_REQUEST", f"请求体必须是 JSON：{exc}", 400)
        with lexicon_lock:
            key = _find_lexicon_key(state.lexicon, term)
            if key is None:
                return _json_error("LEXICON_NOT_FOUND", f"词典里没有收录「{term}」。", 404)
            try:
                row = _build_lexicon_row(body, existing=state.lexicon[key])
            except ValueError as exc:
                return _json_error("BAD_LEXICON_ENTRY", str(exc), 422)
            new_lexicon = dict(state.lexicon)
            new_lexicon[key] = row
            try:
                _write_lexicon(state.settings.lexicon_path, new_lexicon)
            except OSError as exc:
                logger.exception("failed to write lexicon")
                return _json_error("LEXICON_WRITE_FAILED", f"保存读音词典失败：{exc}", 500)
            state.lexicon = new_lexicon
        b_ok = await refresh_lexicon_runtime()
        return {"ok": True, "entry": _lexicon_public(row), "total": len(state.lexicon),
                "b_reloaded": b_ok}

    @app.delete("/api/lexicon/{term}")
    async def lexicon_delete(term: str, request: Request):
        state = request.app.state
        with lexicon_lock:
            key = _find_lexicon_key(state.lexicon, term)
            if key is None:
                return _json_error("LEXICON_NOT_FOUND", f"词典里没有收录「{term}」。", 404)
            new_lexicon = {k: v for k, v in state.lexicon.items() if k != key}
            try:
                _write_lexicon(state.settings.lexicon_path, new_lexicon)
            except OSError as exc:
                logger.exception("failed to write lexicon")
                return _json_error("LEXICON_WRITE_FAILED", f"保存读音词典失败：{exc}", 500)
            state.lexicon = new_lexicon
        b_ok = await refresh_lexicon_runtime()
        return {"ok": True, "deleted": key, "total": len(state.lexicon), "b_reloaded": b_ok}

    # ---------------------------------------------------------- scenarios
    @app.get("/api/scenarios")
    async def scenarios(request: Request):
        return {"scenarios": request.app.state.scenarios}

    # ---------------------------------------------------------- frontend
    frontend = Path(settings.frontend_dir)
    if frontend.is_dir() and (frontend / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(frontend), html=True), name="frontend")
    else:
        @app.get("/")
        async def root_info():
            return {"name": "WuTalk 应用后端", "docs": "/docs", "message": "前端文件未找到"}

    return app


app = create_app()
