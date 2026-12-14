from datetime import datetime, timezone
import re
import aiosqlite
from backend.db.database import Database
from backend.schemas.models import LifeLogOut, MemoryOut, MessageOut


def _row_to_message(row: aiosqlite.Row) -> MessageOut:
    audio_path = row["audio_path"]
    audio_url = f"/api/audio/{audio_path}" if audio_path else None
    keys = row.keys()
    emotion = row["emotion"] if "emotion" in keys and row["emotion"] else ""
    return MessageOut(
        id=row["id"],
        character_id=row["character_id"],
        role=row["role"],
        content=row["content"],
        group_id=row["group_id"],
        source=row["source"],
        emotion=emotion,
        audio_url=audio_url,
        audio_status=row["audio_status"],
        created_at=row["created_at"],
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
    ) -> MessageOut:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                INSERT INTO messages (character_id, role, content, group_id, source, emotion, audio_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (character_id, role, content, group_id, source, emotion, audio_status, created_at),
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
    ) -> MemoryOut:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cursor = await conn.execute(
                """
                INSERT INTO memories (character_id, mem_type, content, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (character_id, mem_type, content, created_at),
            )
            mem_id = cursor.lastrowid
            await conn.commit()
            cur = await conn.execute("SELECT * FROM memories WHERE id = ?", (mem_id,))
            row = await cur.fetchone()
            return MemoryOut(
                id=row["id"],
                character_id=row["character_id"],
                mem_type=row["mem_type"],
                content=row["content"],
                created_at=row["created_at"],
            )

    async def search_memories(
        self,
        character_id: str,
        query: str,
        limit: int = 5,
    ) -> list[MemoryOut]:
        cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", " ", query).strip()
        tokens = [t for t in cleaned.split() if len(t) >= 2]
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            rows: list[aiosqlite.Row] = []

            if tokens and self.db.fts_enabled:
                # 取长度 >= 3 的片段给 trigram FTS5
                fts_terms = [f'"{t}"' for t in tokens if len(t) >= 3][:4]
                if fts_terms:
                    match_expr = " OR ".join(fts_terms)
                    try:
                        cur = await conn.execute(
                            """
                            SELECT m.* FROM memories m
                            JOIN memories_fts f ON m.id = f.rowid
                            WHERE m.character_id = ? AND memories_fts MATCH ?
                            ORDER BY bm25(memories_fts)
                            LIMIT ?
                            """,
                            (character_id, match_expr, limit),
                        )
                        rows = await cur.fetchall()
                    except aiosqlite.OperationalError:
                        rows = []

            if not rows and tokens:
                like_clauses = " OR ".join(["content LIKE ?"] * min(len(tokens), 4))
                params: list = [character_id] + [f"%{t}%" for t in tokens[:4]] + [limit]
                cur = await conn.execute(
                    f"""
                    SELECT * FROM memories
                    WHERE character_id = ? AND ({like_clauses})
                    ORDER BY id DESC LIMIT ?
                    """,
                    params,
                )
                rows = await cur.fetchall()

            if not rows:
                cur = await conn.execute(
                    """
                    SELECT * FROM memories
                    WHERE character_id = ?
                    ORDER BY id DESC LIMIT ?
                    """,
                    (character_id, min(limit, 3)),
                )
                rows = await cur.fetchall()

            return [
                MemoryOut(
                    id=r["id"],
                    character_id=r["character_id"],
                    mem_type=r["mem_type"],
                    content=r["content"],
                    created_at=r["created_at"],
                )
                for r in rows
            ]

    async def list_memories(self, character_id: str, limit: int = 20) -> list[MemoryOut]:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                "SELECT * FROM memories WHERE character_id = ? ORDER BY id DESC LIMIT ?",
                (character_id, limit),
            )
            rows = await cur.fetchall()
            return [
                MemoryOut(
                    id=r["id"],
                    character_id=r["character_id"],
                    mem_type=r["mem_type"],
                    content=r["content"],
                    created_at=r["created_at"],
                )
                for r in rows
            ]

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
