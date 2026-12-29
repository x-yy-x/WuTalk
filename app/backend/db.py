# -*- coding: utf-8 -*-
"""成员 C 的 SQLite 持久化层：会话、轮次、收藏、纠错反馈。

设计要点：
- 只用标准库 sqlite3，数据库文件默认放在 app/backend/runtime/wutalk.db（已 gitignore）；
- 轮次的 asr / understanding / generation / error 以 JSON 文本原样保存，读取时还原；
- 同一个 Database 实例可被多个线程调用（单连接 + 可重入锁）。
"""
from __future__ import annotations

import difflib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_TITLE = "新对话"
TITLE_MAX = 24

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    scene_description TEXT,
    state_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS turns (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    speaker TEXT NOT NULL,
    input_type TEXT NOT NULL,
    text TEXT,
    asr_json TEXT,
    understanding_json TEXT,
    generation_json TEXT,
    error_json TEXT,
    mode TEXT,
    audio_file TEXT,
    audio_mime TEXT,
    corrected_text TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turns_session_seq ON turns(session_id, seq);
CREATE TABLE IF NOT EXISTS favorites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    term TEXT NOT NULL UNIQUE,
    meaning TEXT,
    reading TEXT,
    example TEXT,
    scene TEXT,
    confusable TEXT,
    evidence_json TEXT,
    confidence TEXT,
    source_turn_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id TEXT,
    before TEXT NOT NULL,
    after TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tts_cache (
    cache_key TEXT PRIMARY KEY,
    wu_text TEXT NOT NULL,
    style TEXT,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS personal_terms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_text TEXT NOT NULL,
    target_text TEXT NOT NULL,
    source TEXT DEFAULT 'feedback',
    count INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(source_text, target_text)
);
"""


def derive_term_pairs(before: str, after: str) -> list[dict]:
    """从 before/after 文本差异提取 2-8 字词级替换（单字替换向左扩成词）。"""
    before, after = before or "", after or ""
    if not before or not after or before == after:
        return []
    pairs: list[dict] = []
    seen: set[tuple[str, str]] = set()
    sm = difflib.SequenceMatcher(None, before, after)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag not in ("replace", "insert"):
            continue
        while i2 - i1 < 2 and i1 > 0 and j1 > 0:
            i1 -= 1; j1 -= 1
        while i2 - i1 < 2 and i2 < len(before) and j2 < len(after):
            i2 += 1; j2 += 1
        src = before[i1:i2].strip()
        dst = after[j1:j2].strip()
        # 不把“那个药/那种/这里…”这类泛指代词学成个人纠错词（医疗/金额等严格场景尤其危险）
        generic = ("那个", "那种", "这个", "这种", "哪个", "哪种", "那里", "这里", "哪里",
                   "它", "他", "她", "他们", "她们", "它们", "这东西", "那东西")
        if (2 <= len(src) <= 8 and 2 <= len(dst) <= 8
                and src != dst and "\n" not in src and "\n" not in dst
                and not src.startswith(generic) and not dst.startswith(generic)
                and src not in generic and dst not in generic
                and (src, dst) not in seen):
            seen.add((src, dst))
            pairs.append({"from": src, "to": dst})
    return pairs

FAVORITE_TEXT_FIELDS = ("meaning", "reading", "example", "scene", "confusable", "confidence")


def utc_now() -> str:
    """UTC 时间，形如 2026-12-21T15:30:00Z。"""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _dumps(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _loads(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def _make_title(text: str | None) -> str:
    line = " ".join((text or "").split())
    if not line:
        return DEFAULT_TITLE
    if len(line) > TITLE_MAX:
        return line[:TITLE_MAX] + "…"
    return line


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, timeout=15)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(_SCHEMA)
            cols = [r[1] for r in self._conn.execute("PRAGMA table_info(sessions)").fetchall()]
            if "scene_description" not in cols:
                self._conn.execute("ALTER TABLE sessions ADD COLUMN scene_description TEXT")
            if "state_json" not in cols:
                self._conn.execute("ALTER TABLE sessions ADD COLUMN state_json TEXT")
            # 一次性回填：把历史 feedback 里的词级纠错写入 personal_terms
            cnt = self._conn.execute("SELECT COUNT(*) AS n FROM personal_terms").fetchone()["n"]
            if not cnt:
                fb_rows = self._conn.execute("SELECT before, after FROM feedback ORDER BY id DESC LIMIT 100").fetchall()
                now = utc_now()
                for r in fb_rows:
                    for pair in derive_term_pairs(r["before"], r["after"]):
                        self._conn.execute(
                            """INSERT OR IGNORE INTO personal_terms
                               (source_text, target_text, source, count, created_at, updated_at)
                               VALUES(?,?,?,?,?,?)""",
                            (pair["from"], pair["to"], "feedback", 1, now, now),
                        )
            self._conn.commit()

    # ------------------------------------------------------------------ util
    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def ping(self) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT 1 AS ok").fetchone()
            return bool(row and row["ok"] == 1)

    # -------------------------------------------------------------- sessions
    def create_session(self, session_id: str | None = None, title: str = DEFAULT_TITLE,
                       scene_description: str | None = None) -> dict:
        sid = session_id or "s_" + uuid.uuid4().hex[:16]
        now = utc_now()
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO sessions(id, title, scene_description, created_at, updated_at) VALUES(?,?,?,?,?)",
                    (sid, title or DEFAULT_TITLE, scene_description or None, now, now),
                )
        return self.get_session(sid)  # type: ignore[return-value]

    def get_session_state(self, session_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT state_json FROM sessions WHERE id=?", (session_id,)
            ).fetchone()
        if not row:
            return None
        state = _loads(row["state_json"])
        return state if isinstance(state, dict) else None

    def set_session_state(self, session_id: str, state: dict | None) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE sessions SET state_json=?, updated_at=? WHERE id=?",
                    (_dumps(state) if state is not None else None, utc_now(), session_id),
                )

    def update_session_scene(self, session_id: str, scene_description: str | None) -> dict | None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE sessions SET scene_description=?, updated_at=? WHERE id=?",
                    (scene_description or None, utc_now(), session_id),
                )
        return self.get_session(session_id)

    def get_session(self, session_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        return dict(row) if row else None

    def list_sessions(self, q: str | None = None) -> list[dict]:
        """会话列表；给 q 时按标题或任意轮次文本做包含搜索（% _ \\ 会被转义）。"""
        sql = """
            SELECT s.id, s.title, s.scene_description, s.created_at, s.updated_at,
                   (SELECT COUNT(*) FROM turns t WHERE t.session_id = s.id) AS turn_count,
                   (SELECT COALESCE(t.corrected_text, t.text) FROM turns t
                     WHERE t.session_id = s.id ORDER BY t.seq DESC LIMIT 1) AS preview
            FROM sessions s
        """
        params: list = []
        if q:
            pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            sql += """
                WHERE (s.title LIKE ? ESCAPE '\\' OR EXISTS (
                    SELECT 1 FROM turns t WHERE t.session_id = s.id
                      AND (COALESCE(t.corrected_text, t.text) LIKE ? ESCAPE '\\'
                           OR t.text LIKE ? ESCAPE '\\')
                ))
            """
            params = [pattern, pattern, pattern]
        sql += " ORDER BY s.updated_at DESC, s.created_at DESC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            with self._conn:
                cur = self._conn.execute("DELETE FROM sessions WHERE id=?", (session_id,))
        return cur.rowcount > 0

    def undo_last_turn(self, session_id: str) -> dict | None:
        """Delete the newest turn in a session; return removed turn + its audio file."""
        with self._lock:
            with self._conn:
                row = self._conn.execute(
                    "SELECT * FROM turns WHERE session_id=? ORDER BY seq DESC LIMIT 1",
                    (session_id,),
                ).fetchone()
                if row is None:
                    return None
                turn = self._turn_from_row(row)
                audio_file = row["audio_file"]
                self._conn.execute("DELETE FROM turns WHERE id=?", (row["id"],))
                remaining = int(self._conn.execute(
                    "SELECT COUNT(*) AS n FROM turns WHERE session_id=?", (session_id,)
                ).fetchone()["n"])
                now = utc_now()
                if remaining:
                    self._conn.execute(
                        "UPDATE sessions SET updated_at=? WHERE id=?", (now, session_id)
                    )
                else:
                    self._conn.execute(
                        "UPDATE sessions SET title=?, state_json=NULL, updated_at=? WHERE id=?",
                        (DEFAULT_TITLE, now, session_id),
                    )
        return {"turn": turn, "audio_file": audio_file, "remaining": remaining}

    def session_audio_files(self, session_id: str) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT audio_file FROM turns WHERE session_id=? AND audio_file IS NOT NULL",
                (session_id,),
            ).fetchall()
        return [r["audio_file"] for r in rows if r["audio_file"]]

    # ----------------------------------------------------------------- turns
    @staticmethod
    def _turn_from_row(row: sqlite3.Row) -> dict:
        d = {
            "id": row["id"],
            "session_id": row["session_id"],
            "seq": row["seq"],
            "speaker": row["speaker"],
            "input_type": row["input_type"],
            "text": row["text"],
            "asr": _loads(row["asr_json"]),
            "understanding": _loads(row["understanding_json"]),
            "generation": _loads(row["generation_json"]),
            "error": _loads(row["error_json"]),
            "mode": row["mode"],
            "corrected_text": row["corrected_text"],
            "created_at": row["created_at"],
            "input_audio_url": f"/api/media/{row['id']}" if row["audio_file"] else None,
        }
        return d

    def add_turn(
        self,
        *,
        session_id: str,
        speaker: str,
        input_type: str,
        text: str | None,
        asr: Any = None,
        understanding: Any = None,
        generation: Any = None,
        error: Any = None,
        mode: str | None = None,
        audio_file: str | None = None,
        audio_mime: str | None = None,
        turn_id: str | None = None,
        created_at: str | None = None,
    ) -> dict:
        tid = turn_id or "t_" + uuid.uuid4().hex[:16]
        now = created_at or utc_now()
        with self._lock:
            with self._conn:
                row = self._conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM turns WHERE session_id=?",
                    (session_id,),
                ).fetchone()
                seq = int(row["n"])
                self._conn.execute(
                    """INSERT INTO turns(id, session_id, seq, speaker, input_type, text,
                                         asr_json, understanding_json, generation_json, error_json,
                                         mode, audio_file, audio_mime, corrected_text, created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        tid, session_id, seq, speaker, input_type, text,
                        _dumps(asr), _dumps(understanding), _dumps(generation), _dumps(error),
                        mode, audio_file, audio_mime, None, now,
                    ),
                )
                self._conn.execute(
                    """UPDATE sessions
                          SET updated_at=?,
                              title = CASE WHEN title=? OR title IS NULL OR title=''
                                           THEN ? ELSE title END
                        WHERE id=?""",
                    (now, DEFAULT_TITLE, _make_title(text), session_id),
                )
        turn = self.get_turn(tid)
        assert turn is not None
        return turn

    def get_turn(self, turn_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM turns WHERE id=?", (turn_id,)).fetchone()
        return self._turn_from_row(row) if row else None

    def get_turns(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM turns WHERE session_id=? ORDER BY seq ASC", (session_id,)
            ).fetchall()
        return [self._turn_from_row(r) for r in rows]

    def recent_texts(self, session_id: str, limit: int = 4) -> list[str]:
        """最近 N 轮文本（时间顺序），供 B 的 context.history 使用。"""
        with self._lock:
            rows = self._conn.execute(
                """SELECT COALESCE(corrected_text, text) AS txt FROM turns
                    WHERE session_id=? AND COALESCE(corrected_text, text) IS NOT NULL
                          AND COALESCE(corrected_text, text) <> ''
                    ORDER BY seq DESC LIMIT ?""",
                (session_id, limit),
            ).fetchall()
        return [r["txt"] for r in reversed(rows)]

    def get_turn_audio(self, turn_id: str) -> tuple[str, str | None] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT audio_file, audio_mime FROM turns WHERE id=?", (turn_id,)
            ).fetchone()
        if not row or not row["audio_file"]:
            return None
        return row["audio_file"], row["audio_mime"]

    def update_turn_tts(
        self, turn_id: str, tts_audio_url: str, duration_s: Any = None, timing_ms: Any = None
    ) -> dict | None:
        with self._lock:
            with self._conn:
                row = self._conn.execute(
                    "SELECT generation_json FROM turns WHERE id=?", (turn_id,)
                ).fetchone()
                if row is None:
                    return None
                gen = _loads(row["generation_json"])
                if not isinstance(gen, dict):
                    return self.get_turn(turn_id)
                gen["tts_audio_url"] = tts_audio_url
                if duration_s is not None:
                    gen["tts_duration_s"] = duration_s
                if timing_ms is not None:
                    gen["tts_timing_ms"] = timing_ms
                self._conn.execute(
                    "UPDATE turns SET generation_json=? WHERE id=?", (_dumps(gen), turn_id)
                )
        return self.get_turn(turn_id)

    def set_corrected_text(self, turn_id: str, corrected: str) -> dict | None:
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    "UPDATE turns SET corrected_text=? WHERE id=?", (corrected, turn_id)
                )
        return self.get_turn(turn_id) if cur.rowcount else None

    def update_turn_analysis(self, turn_id: str, *, text: str, asr: Any, understanding: Any,
                             generation: Any = None, error: Any = None, mode: str | None = None) -> dict | None:
        """确认/纠正后重算当前轮：覆盖 text、asr/understanding/generation/error/mode。"""
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    """UPDATE turns SET text=?, asr_json=?, understanding_json=?, generation_json=?,
                                        error_json=?, mode=?, corrected_text=NULL
                        WHERE id=?""",
                    (text, _dumps(asr), _dumps(understanding), _dumps(generation),
                     _dumps(error), mode, turn_id),
                )
        return self.get_turn(turn_id) if cur.rowcount else None

    # -------------------------------------------------------------- favorites
    @staticmethod
    def _favorite_from_row(row: sqlite3.Row) -> dict:
        d = dict(row)
        d["evidence"] = _loads(d.pop("evidence_json")) or []
        return d

    def add_favorite(self, data: dict) -> tuple[dict, bool]:
        term = str(data.get("term") or "").strip()
        now = utc_now()
        fields = {k: (str(data[k]).strip() if data.get(k) is not None else None)
                  for k in FAVORITE_TEXT_FIELDS}
        for k in ("meaning", "reading", "example", "scene", "confusable"):
            if fields.get(k) == "":
                fields[k] = None
        evidence = data.get("evidence")
        if not isinstance(evidence, list):
            evidence = [evidence] if evidence else []
        evidence = [str(e) for e in evidence][:20]
        source_turn_id = data.get("source_turn_id")
        with self._lock:
            row = self._conn.execute("SELECT * FROM favorites WHERE term=?", (term,)).fetchone()
            if row:
                return self._favorite_from_row(row), False
            with self._conn:
                self._conn.execute(
                    """INSERT INTO favorites(term, meaning, reading, example, scene, confusable,
                                             evidence_json, confidence, source_turn_id, created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (
                        term, fields["meaning"], fields["reading"], fields["example"],
                        fields["scene"], fields["confusable"], _dumps(evidence),
                        fields["confidence"], source_turn_id, now,
                    ),
                )
            row = self._conn.execute("SELECT * FROM favorites WHERE term=?", (term,)).fetchone()
        return self._favorite_from_row(row), True

    def list_favorites(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM favorites ORDER BY created_at DESC, id DESC"
            ).fetchall()
        return [self._favorite_from_row(r) for r in rows]

    def is_favorite(self, term: str) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT 1 FROM favorites WHERE term=?", (term,)).fetchone()
        return row is not None

    def delete_favorite(self, favorite_id: int) -> bool:
        with self._lock:
            with self._conn:
                cur = self._conn.execute("DELETE FROM favorites WHERE id=?", (favorite_id,))
        return cur.rowcount > 0

    # -------------------------------------------------------------- TTS cache
    def get_tts_cache(self, cache_key: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT result_json FROM tts_cache WHERE cache_key=?", (cache_key,)
            ).fetchone()
        if row is None:
            return None
        data = _loads(row["result_json"])
        return data if isinstance(data, dict) else None

    def put_tts_cache(self, cache_key: str, wu_text: str, style: str | None, result: dict) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """INSERT INTO tts_cache(cache_key, wu_text, style, result_json, created_at)
                       VALUES(?,?,?,?,?)
                       ON CONFLICT(cache_key) DO UPDATE SET
                           result_json=excluded.result_json, created_at=excluded.created_at""",
                    (cache_key, wu_text, style, _dumps(result), utc_now()),
                )

    # --------------------------------------------------------------- feedback
    def add_feedback(self, turn_id: str | None, before: str, after: str) -> dict:
        now = utc_now()
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    "INSERT INTO feedback(turn_id, before, after, created_at) VALUES(?,?,?,?)",
                    (turn_id, before, after, now),
                )
                if turn_id:
                    self._conn.execute(
                        "UPDATE turns SET corrected_text=? WHERE id=?", (after, turn_id)
                    )
                for pair in derive_term_pairs(before, after):
                    self._upsert_personal_term(pair["from"], pair["to"], "feedback", now)
        return {"id": cur.lastrowid, "turn_id": turn_id, "before": before, "after": after,
                "created_at": now}

    def _upsert_personal_term(self, src: str, dst: str, source: str, now: str | None = None) -> None:
        now = now or utc_now()
        self._conn.execute(
            """INSERT INTO personal_terms(source_text, target_text, source, count, created_at, updated_at)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(source_text, target_text)
               DO UPDATE SET count=count+1, source=excluded.source, updated_at=excluded.updated_at""",
            (src, dst, source, 1, now, now),
        )

    def add_personal_term(self, src: str, dst: str, source: str = "manual") -> dict:
        with self._lock:
            with self._conn:
                self._upsert_personal_term(src, dst, source)
            row = self._conn.execute(
                "SELECT * FROM personal_terms WHERE source_text=? AND target_text=?",
                (src, dst),
            ).fetchone()
        return self._personal_term_dict(row)

    @staticmethod
    def _personal_term_dict(row: sqlite3.Row) -> dict:
        return {"id": row["id"], "from": row["source_text"], "to": row["target_text"],
                "source": row["source"], "count": row["count"],
                "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def list_personal_terms(self, limit: int = 100) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM personal_terms ORDER BY updated_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._personal_term_dict(r) for r in rows]

    def delete_personal_term(self, term_id: int) -> bool:
        with self._lock:
            with self._conn:
                cur = self._conn.execute("DELETE FROM personal_terms WHERE id=?", (term_id,))
        return cur.rowcount > 0

    def personal_corrections(self, limit: int = 20) -> list[dict]:
        """个人纠错词（来自反馈 + 手动添加），供 B 的纠错候选召回。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT source_text, target_text FROM personal_terms ORDER BY updated_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [{"from": r["source_text"], "to": r["target_text"]} for r in rows]

    def list_feedback(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM feedback ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]
