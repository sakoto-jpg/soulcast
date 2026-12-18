from datetime import datetime, timedelta, timezone
import json
import re
import aiosqlite
from backend.db.database import Database
from backend.schemas.models import LifeLogOut, LinkCardOut, MemoryOut, MessageOut, SurfItemOut


def _parse_link_card(raw: str | None) -> LinkCardOut | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("title") and data.get("url"):
            return LinkCardOut.model_validate(data)
    except Exception:
        return None
    return None


def _row_to_message(row: aiosqlite.Row) -> MessageOut:
    audio_path = row["audio_path"]
    audio_url = f"/api/audio/{audio_path}" if audio_path else None
    keys = row.keys()
    emotion = row["emotion"] if "emotion" in keys and row["emotion"] else ""
    link_card = _parse_link_card(row["link_card"]) if "link_card" in keys else None
    return MessageOut(
        id=row["id"],
        character_id=row["character_id"],
        role=row["role"],
        content=row["content"],
        group_id=row["group_id"],
        source=row["source"],
        emotion=emotion,
        link_card=link_card,
        audio_url=audio_url,
        audio_status=row["audio_status"],
        created_at=row["created_at"],
    )


def _row_to_surf_item(row: aiosqlite.Row) -> SurfItemOut:
    keys = row.keys()
    return SurfItemOut(
        id=row["id"],
        character_id=row["character_id"],
        source_type=row["source_type"],
        item_key=row["item_key"],
        title=row["title"],
        url=row["url"],
        author=row["author"],
        author_uid=row["author_uid"] if "author_uid" in keys and row["author_uid"] else "",
        source_account_role=(
            row["source_account_role"] if "source_account_role" in keys and row["source_account_role"] else ""
        ),
        evidence_level=row["evidence_level"] if "evidence_level" in keys and row["evidence_level"] else "",
        published_at=row["published_at"] if "published_at" in keys and row["published_at"] else "",
        summary=row["summary"],
        shared=bool(row["shared"]),
        created_at=row["created_at"],
    )


def _row_to_memory(row: aiosqlite.Row) -> MemoryOut:
    keys = row.keys()
    raw_meta = row["metadata_json"] if "metadata_json" in keys and row["metadata_json"] else "{}"
    try:
        meta = json.loads(raw_meta)
        if not isinstance(meta, dict):
            meta = {}
    except Exception:
        meta = {}
    return MemoryOut(
        id=row["id"],
        character_id=row["character_id"],
        scope=row["scope"] if "scope" in keys and row["scope"] else "unknown",
        mem_type=row["mem_type"],
        content=row["content"],
        event_at=row["event_at"] if "event_at" in keys and row["event_at"] else "",
        valid_from=row["valid_from"] if "valid_from" in keys and row["valid_from"] else "",
        valid_to=row["valid_to"] if "valid_to" in keys and row["valid_to"] else "",
        observed_at=row["observed_at"] if "observed_at" in keys and row["observed_at"] else "",
        source_type=row["source_type"] if "source_type" in keys and row["source_type"] else "legacy",
        source_ref=row["source_ref"] if "source_ref" in keys and row["source_ref"] else "",
        attribution=row["attribution"] if "attribution" in keys and row["attribution"] else "unknown",
        evidence_level=row["evidence_level"] if "evidence_level" in keys and row["evidence_level"] else "inference",
        confidence=float(row["confidence"]) if "confidence" in keys and row["confidence"] is not None else 0.6,
        importance=float(row["importance"]) if "importance" in keys and row["importance"] is not None else 0.5,
        status=row["status"] if "status" in keys and row["status"] else "active",
        supersedes_id=row["supersedes_id"] if "supersedes_id" in keys else None,
        metadata=meta,
        created_at=row["created_at"],
        updated_at=row["updated_at"] if "updated_at" in keys and row["updated_at"] else "",
    )


def _row_to_life_log(row: aiosqlite.Row) -> LifeLogOut:
    return LifeLogOut(
        id=row["id"],
        character_id=row["character_id"],
        log_date=row["log_date"],
        time_label=row["time_label"],
        mood=row["mood"],
        activity=row["activity"],
        content=row["content"],
        weather_snapshot=row["weather_snapshot"],
        created_at=row["created_at"],
    )


class Repository:
    def __init__(self, db: Database):
        self.db = db

    # ===== Messages =====

    async def add_message(
        self,
        character_id: str,
        role: str,
        content: str,
        group_id: str,
        created_at: str,
        source: str = "chat",
        emotion: str = "",
        audio_status: str = "none",
        link_card: LinkCardOut | dict | None = None,
    ) -> MessageOut:
        card_json = ""
        if link_card is not None:
            if isinstance(link_card, LinkCardOut):
                card_json = link_card.model_dump_json()
            else:
                card_json = json.dumps(link_card, ensure_ascii=False)
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                INSERT INTO messages (character_id, role, content, group_id, source, emotion, link_card, audio_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (character_id, role, content, group_id, source, emotion, card_json, audio_status, created_at),
            )
            msg_id = cursor.lastrowid
            await conn.commit()
            cur = await conn.execute("SELECT * FROM messages WHERE id = ?", (msg_id,))
            row = await cur.fetchone()
            return _row_to_message(row)

    async def get_message(self, message_id: int) -> MessageOut | None:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,))
            row = await cur.fetchone()
            return _row_to_message(row) if row else None

    async def update_message_audio(
        self,
        message_id: int,
        audio_status: str,
        audio_path: str | None = None,
    ) -> MessageOut | None:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute(
                """
                UPDATE messages
                SET audio_status = ?, audio_path = COALESCE(?, audio_path)
                WHERE id = ?
                """,
                (audio_status, audio_path, message_id),
            )
            await conn.commit()
            cur = await conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,))
            row = await cur.fetchone()
            return _row_to_message(row) if row else None

    async def list_messages(
        self,
        character_id: str,
        limit: int = 50,
        before_id: int | None = None,
    ) -> list[MessageOut]:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            if before_id is not None:
                cur = await conn.execute(
                    """
                    SELECT * FROM messages
                    WHERE character_id = ? AND id < ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (character_id, before_id, limit),
                )
            else:
                cur = await conn.execute(
                    """
                    SELECT * FROM messages
                    WHERE character_id = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (character_id, limit),
                )
            rows = await cur.fetchall()
            return [_row_to_message(r) for r in reversed(rows)]

    async def get_last_message(self, character_id: str) -> MessageOut | None:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                "SELECT * FROM messages WHERE character_id = ? ORDER BY id DESC LIMIT 1",
                (character_id,),
            )
            row = await cur.fetchone()
            return _row_to_message(row) if row else None

    async def list_messages_by_date(self, character_id: str, date_prefix: str) -> list[MessageOut]:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                """
                SELECT * FROM messages
                WHERE character_id = ? AND created_at LIKE ?
                ORDER BY id ASC
                """,
                (character_id, f"{date_prefix}%"),
            )
            rows = await cur.fetchall()
            return [_row_to_message(r) for r in rows]

    # ===== Life Logs =====

    async def add_life_log(
        self,
        character_id: str,
        log_date: str,
        time_label: str,
        mood: str,
        activity: str,
        content: str,
        weather_snapshot: str,
        created_at: str,
    ) -> LifeLogOut:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                INSERT INTO life_logs
                    (character_id, log_date, time_label, mood, activity, content, weather_snapshot, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (character_id, log_date, time_label, mood, activity, content, weather_snapshot, created_at),
            )
            log_id = cursor.lastrowid
            await conn.commit()
            cur = await conn.execute("SELECT * FROM life_logs WHERE id = ?", (log_id,))
            row = await cur.fetchone()
            return _row_to_life_log(row)

    async def list_life_logs(self, character_id: str, log_date: str) -> list[LifeLogOut]:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                """
                SELECT * FROM life_logs
                WHERE character_id = ? AND log_date = ?
                ORDER BY id ASC
                """,
                (character_id, log_date),
            )
            rows = await cur.fetchall()
            return [_row_to_life_log(r) for r in rows]

    async def get_latest_life_log(self, character_id: str) -> LifeLogOut | None:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                "SELECT * FROM life_logs WHERE character_id = ? ORDER BY id DESC LIMIT 1",
                (character_id,),
            )
            row = await cur.fetchone()
            return _row_to_life_log(row) if row else None

    # ===== Memories =====

    async def add_memory(
        self,
        character_id: str,
        mem_type: str,
        content: str,
        created_at: str,
        *,
        scope: str = "unknown",
        event_at: str = "",
        valid_from: str = "",
        valid_to: str = "",
        observed_at: str = "",
        source_type: str = "legacy",
        source_ref: str = "",
        attribution: str = "unknown",
        evidence_level: str = "inference",
        confidence: float = 0.6,
        importance: float = 0.5,
        status: str = "active",
        supersedes_id: int | None = None,
        metadata: dict | None = None,
        updated_at: str = "",
    ) -> MemoryOut:
        meta_json = json.dumps(metadata or {}, ensure_ascii=False)
        upd = updated_at or created_at
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                INSERT INTO memories (
                    character_id, scope, mem_type, content,
                    event_at, valid_from, valid_to, observed_at,
                    source_type, source_ref, attribution, evidence_level,
                    confidence, importance, status, supersedes_id,
                    metadata_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    character_id,
                    scope,
                    mem_type,
                    content,
                    event_at,
                    valid_from,
                    valid_to,
                    observed_at or created_at,
                    source_type,
                    source_ref,
                    attribution,
                    evidence_level,
                    float(confidence),
                    float(importance),
                    status,
                    supersedes_id,
                    meta_json,
                    created_at,
                    upd,
                ),
            )
            mem_id = cursor.lastrowid
            await conn.commit()
            cur = await conn.execute("SELECT * FROM memories WHERE id = ?", (mem_id,))
            row = await cur.fetchone()
            return _row_to_memory(row)

    async def find_duplicate_memory(
        self,
        character_id: str,
        scope: str,
        source_ref: str,
        content: str,
    ) -> MemoryOut | None:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            if source_ref:
                cur = await conn.execute(
                    """
                    SELECT * FROM memories
                    WHERE character_id = ? AND scope = ? AND source_ref = ? AND content = ? AND status = 'active'
                    ORDER BY id DESC LIMIT 1
                    """,
                    (character_id, scope, source_ref, content),
                )
                row = await cur.fetchone()
                if row:
                    return _row_to_memory(row)
            cur = await conn.execute(
                """
                SELECT * FROM memories
                WHERE character_id = ? AND scope = ? AND content = ? AND status = 'active'
                ORDER BY id DESC LIMIT 1
                """,
                (character_id, scope, content),
            )
            row = await cur.fetchone()
            return _row_to_memory(row) if row else None

    async def supersede_memory(
        self,
        old_memory_id: int,
        new_memory: MemoryOut,
        updated_at: str,
    ) -> None:
        async with self.db.connect() as conn:
            await conn.execute(
                "UPDATE memories SET status = 'superseded', updated_at = ? WHERE id = ?",
                (updated_at, old_memory_id),
            )
            await conn.execute(
                "UPDATE memories SET supersedes_id = ?, updated_at = ? WHERE id = ?",
                (old_memory_id, updated_at, new_memory.id),
            )
            await conn.commit()

    async def recall_memories(
        self,
        character_id: str,
        query: str,
        scopes: list[str] | None = None,
        statuses: tuple[str, ...] = ("active",),
        limit: int = 8,
    ) -> list[MemoryOut]:
        cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", " ", query or "").strip()
        tokens = [t for t in cleaned.split() if len(t) >= 2]
        # 额外切出中文 2~4 字核心词，提高口语长句下的召回率
        if len(tokens) == 1 and len(tokens[0]) > 6:
            s = tokens[0]
            tokens = [s[i : i + 3] for i in range(0, min(len(s) - 2, 12), 2)]

        scope_sql = ""
        scope_params: list = []
        if scopes:
            placeholders = ",".join(["?"] * len(scopes))
            scope_sql = f" AND m.scope IN ({placeholders})"
            scope_params = list(scopes)

        status_placeholders = ",".join(["?"] * len(statuses))
        status_sql = f" AND m.status IN ({status_placeholders})"
        status_params = list(statuses)

        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            rows: list[aiosqlite.Row] = []

            if tokens and self.db.fts_enabled:
                fts_terms = [f'"{t}"' for t in tokens if len(t) >= 3][:5]
                if fts_terms:
                    match_expr = " OR ".join(fts_terms)
                    try:
                        cur = await conn.execute(
                            f"""
                            SELECT m.* FROM memories m
                            JOIN memories_fts f ON m.id = f.rowid
                            WHERE m.character_id = ? {status_sql} {scope_sql} AND memories_fts MATCH ?
                            ORDER BY bm25(memories_fts), m.importance DESC, m.id DESC
                            LIMIT ?
                            """,
                            [character_id] + status_params + scope_params + [match_expr, limit * 2],
                        )
                        rows = await cur.fetchall()
                    except aiosqlite.OperationalError:
                        rows = []

            if not rows and tokens:
                like_clauses = " OR ".join(["m.content LIKE ?"] * min(len(tokens), 5))
                params: list = (
                    [character_id]
                    + status_params
                    + scope_params
                    + [f"%{t}%" for t in tokens[:5]]
                    + [limit * 2]
                )
                cur = await conn.execute(
                    f"""
                    SELECT m.* FROM memories m
                    WHERE m.character_id = ? {status_sql} {scope_sql} AND ({like_clauses})
                    ORDER BY m.importance DESC, m.confidence DESC, m.id DESC
                    LIMIT ?
                    """,
                    params,
                )
                rows = await cur.fetchall()

            if not rows:
                cur = await conn.execute(
                    f"""
                    SELECT m.* FROM memories m
                    WHERE m.character_id = ? {status_sql} {scope_sql}
                    ORDER BY m.importance DESC, m.id DESC
                    LIMIT ?
                    """,
                    [character_id] + status_params + scope_params + [min(limit, 3)],
                )
                rows = await cur.fetchall()

            return [_row_to_memory(r) for r in rows[:limit]]

    async def search_memories(
        self,
        character_id: str,
        query: str,
        limit: int = 5,
    ) -> list[MemoryOut]:
        return await self.recall_memories(character_id, query, limit=limit)

    async def list_memories(
        self,
        character_id: str,
        limit: int = 20,
        scope: str | None = None,
        status: str | None = "active",
    ) -> list[MemoryOut]:
        clauses = ["character_id = ?"]
        params: list = [character_id]
        if scope:
            clauses.append("scope = ?")
            params.append(scope)
        if status:
            clauses.append("status = ?")
            params.append(status)
        params.append(limit)
        where_sql = " AND ".join(clauses)
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                f"SELECT * FROM memories WHERE {where_sql} ORDER BY id DESC LIMIT ?",
                params,
            )
            rows = await cur.fetchall()
            return [_row_to_memory(r) for r in rows]

    # ===== App State (KV) =====

    async def get_state(self, key: str, default: str | None = None) -> str | None:
        async with self.db.connect() as conn:
            cur = await conn.execute("SELECT value FROM app_state WHERE key = ?", (key,))
            row = await cur.fetchone()
            return row[0] if row else default

    async def set_state(self, key: str, value: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        async with self.db.connect() as conn:
            await conn.execute(
                """
                INSERT INTO app_state (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, now),
            )
            await conn.commit()

    # ===== Surf Items (B站冲浪与回放见闻) =====

    async def has_surf_item(self, character_id: str, item_key: str) -> bool:
        async with self.db.connect() as conn:
            cur = await conn.execute(
                "SELECT 1 FROM surf_items WHERE character_id = ? AND item_key = ? LIMIT 1",
                (character_id, item_key),
            )
            return (await cur.fetchone()) is not None

    async def add_surf_item(
        self,
        character_id: str,
        source_type: str,
        item_key: str,
        title: str,
        url: str,
        author: str,
        summary: str,
        created_at: str,
        shared: bool = False,
        author_uid: str = "",
        source_account_role: str = "",
        evidence_level: str = "",
        published_at: str = "",
    ) -> SurfItemOut:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute(
                """
                INSERT OR IGNORE INTO surf_items (
                    character_id, source_type, item_key, title, url,
                    author, author_uid, source_account_role, evidence_level, published_at,
                    summary, shared, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    character_id,
                    source_type,
                    item_key,
                    title,
                    url,
                    author,
                    author_uid,
                    source_account_role,
                    evidence_level,
                    published_at,
                    summary,
                    1 if shared else 0,
                    created_at,
                ),
            )
            await conn.commit()
            cur = await conn.execute(
                "SELECT * FROM surf_items WHERE character_id = ? AND item_key = ?",
                (character_id, item_key),
            )
            row = await cur.fetchone()
            return _row_to_surf_item(row)

    async def mark_surf_item_shared(self, item_id: int) -> None:
        async with self.db.connect() as conn:
            await conn.execute("UPDATE surf_items SET shared = 1 WHERE id = ?", (item_id,))
            await conn.commit()

    async def list_surf_items(self, character_id: str, limit: int = 20) -> list[SurfItemOut]:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                "SELECT * FROM surf_items WHERE character_id = ? ORDER BY id DESC LIMIT ?",
                (character_id, limit),
            )
            rows = await cur.fetchall()
            return [_row_to_surf_item(r) for r in rows]

    async def list_recent_surf_items(
        self,
        character_id: str,
        hours: int = 48,
        limit: int = 5,
    ) -> list[SurfItemOut]:
        items = await self.list_surf_items(character_id, limit=max(limit * 2, 10))
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        recent: list[SurfItemOut] = []
        for item in items:
            try:
                dt = datetime.fromisoformat(item.created_at)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if dt >= cutoff:
                    recent.append(item)
            except Exception:
                recent.append(item)
            if len(recent) >= limit:
                break
        return recent
