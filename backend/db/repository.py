from datetime import datetime, timedelta, timezone
import json
import re
import aiosqlite
from backend.db.database import Database
from backend.schemas.models import (
    LifeLogOut,
    LinkCardOut,
    MemoryOut,
    MemorySourceOut,
    MessageOut,
    SurfItemOut,
)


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
        memory_status=(
            row["memory_status"] if "memory_status" in keys and row["memory_status"] else "completed"
        ),
        raw_text=row["raw_text"] if "raw_text" in keys and row["raw_text"] else "",
        retry_count=int(row["retry_count"]) if "retry_count" in keys and row["retry_count"] is not None else 0,
        last_attempt_at=row["last_attempt_at"] if "last_attempt_at" in keys and row["last_attempt_at"] else "",
        next_retry_at=row["next_retry_at"] if "next_retry_at" in keys and row["next_retry_at"] else "",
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
        source_count=int(row["source_count"]) if "source_count" in keys and row["source_count"] else 1,
        metadata=meta,
        created_at=row["created_at"],
        updated_at=row["updated_at"] if "updated_at" in keys and row["updated_at"] else "",
    )


def _row_to_memory_source(row: aiosqlite.Row) -> MemorySourceOut:
    raw_meta = row["metadata_json"] or "{}"
    try:
        meta = json.loads(raw_meta)
        if not isinstance(meta, dict):
            meta = {}
    except Exception:
        meta = {}
    return MemorySourceOut(
        id=row["id"],
        memory_id=row["memory_id"],
        character_id=row["character_id"],
        source_type=row["source_type"],
        source_ref=row["source_ref"] or "",
        evidence_level=row["evidence_level"] or "inference",
        observed_at=row["observed_at"] or "",
        snippet=row["snippet"] or "",
        metadata=meta,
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
            await conn.execute(
                """
                INSERT OR IGNORE INTO memory_sources (
                    memory_id, character_id, source_type, source_ref,
                    evidence_level, observed_at, snippet, metadata_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mem_id,
                    character_id,
                    source_type or "legacy",
                    source_ref or "",
                    evidence_level or "inference",
                    observed_at or created_at,
                    content[:300],
                    meta_json,
                    created_at,
                ),
            )
            await conn.commit()
            cur = await conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m WHERE m.id = ?
                """,
                (mem_id,),
            )
            row = await cur.fetchone()
            return _row_to_memory(row)

    async def find_duplicate_memory(
        self,
        character_id: str,
        scope: str,
        source_ref: str,
        content: str,
    ) -> MemoryOut | None:
        norm_target = re.sub(r"[\s，。！？!?,.;；：:\"'“”‘’]+", "", content or "").lower()
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            if source_ref:
                cur = await conn.execute(
                    """
                    SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                    FROM memories m
                    WHERE m.character_id = ? AND m.scope = ? AND m.source_ref = ? AND m.content = ? AND m.status = 'active'
                    ORDER BY m.id DESC LIMIT 1
                    """,
                    (character_id, scope, source_ref, content),
                )
                row = await cur.fetchone()
                if row:
                    return _row_to_memory(row)
            cur = await conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m
                WHERE m.character_id = ? AND m.scope = ? AND m.status = 'active'
                ORDER BY m.id DESC LIMIT 100
                """,
                (character_id, scope),
            )
            rows = await cur.fetchall()
            for r in rows:
                if r["content"] == content:
                    return _row_to_memory(r)
                norm_existing = re.sub(r"[\s，。！？!?,.;；：:\"'“”‘’]+", "", r["content"] or "").lower()
                if norm_target and norm_existing == norm_target:
                    return _row_to_memory(r)
            return None

    async def attach_memory_source(
        self,
        character_id: str,
        memory_id: int,
        *,
        source_type: str,
        source_ref: str,
        evidence_level: str,
        observed_at: str,
        snippet: str,
        metadata: dict | None,
        updated_at: str,
        new_confidence: float,
        new_importance: float,
        upgraded_evidence: str | None = None,
    ) -> tuple[bool, MemoryOut]:
        """在单事务内向已有记忆追加新来源并强化置信度/重要性（同来源幂等忽略）。"""
        meta_json = json.dumps(metadata or {}, ensure_ascii=False)
        async with aiosqlite.connect(self.db.db_path, isolation_level=None) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cur = await conn.execute(
                    "SELECT id FROM memories WHERE id = ? AND character_id = ? AND status = 'active'",
                    (memory_id, character_id),
                )
                if (await cur.fetchone()) is None:
                    raise ValueError(f"Active memory {memory_id} not found for character '{character_id}'")

                ins = await conn.execute(
                    """
                    INSERT OR IGNORE INTO memory_sources (
                        memory_id, character_id, source_type, source_ref,
                        evidence_level, observed_at, snippet, metadata_json, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        memory_id,
                        character_id,
                        source_type or "legacy",
                        source_ref or "",
                        evidence_level or "inference",
                        observed_at or updated_at,
                        snippet[:300],
                        meta_json,
                        updated_at,
                    ),
                )
                attached = ins.rowcount == 1
                if attached:
                    await conn.execute(
                        """
                        UPDATE memories
                        SET confidence = ?,
                            importance = ?,
                            evidence_level = COALESCE(?, evidence_level),
                            updated_at = ?
                        WHERE id = ? AND character_id = ?
                        """,
                        (
                            float(new_confidence),
                            float(new_importance),
                            upgraded_evidence,
                            updated_at,
                            memory_id,
                            character_id,
                        ),
                    )
                await conn.execute("COMMIT")
            except Exception:
                await conn.execute("ROLLBACK")
                raise

            cur2 = await conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m WHERE m.id = ?
                """,
                (memory_id,),
            )
            row = await cur2.fetchone()
            return attached, _row_to_memory(row)

    async def list_memory_sources(self, character_id: str, memory_id: int) -> list[MemorySourceOut]:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                """
                SELECT * FROM memory_sources
                WHERE character_id = ? AND memory_id = ?
                ORDER BY id ASC
                """,
                (character_id, memory_id),
            )
            rows = await cur.fetchall()
            return [_row_to_memory_source(r) for r in rows]

    async def mark_memories_disputed(
        self,
        character_id: str,
        memory_a_id: int,
        memory_b_id: int,
        reason: str,
        updated_at: str,
    ) -> None:
        """在单事务内将同一角色下存在冲突的两条记忆双向标记为 disputed 并记录关联。"""
        async with aiosqlite.connect(self.db.db_path, isolation_level=None) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            try:
                for mid, other_id in ((memory_a_id, memory_b_id), (memory_b_id, memory_a_id)):
                    cur = await conn.execute(
                        "SELECT id, metadata_json FROM memories WHERE id = ? AND character_id = ?",
                        (mid, character_id),
                    )
                    row = await cur.fetchone()
                    if row is None:
                        raise ValueError(f"Memory {mid} not found for character '{character_id}'")
                    try:
                        meta = json.loads(row["metadata_json"] or "{}")
                        if not isinstance(meta, dict):
                            meta = {}
                    except Exception:
                        meta = {}
                    conflicts = list(meta.get("conflict_with") or [])
                    if other_id not in conflicts:
                        conflicts.append(other_id)
                    meta["conflict_with"] = conflicts
                    if reason:
                        meta["conflict_reason"] = reason[:200]
                    await conn.execute(
                        """
                        UPDATE memories
                        SET status = 'disputed', metadata_json = ?, updated_at = ?
                        WHERE id = ? AND character_id = ?
                        """,
                        (json.dumps(meta, ensure_ascii=False), updated_at, mid, character_id),
                    )
                await conn.execute("COMMIT")
            except Exception:
                await conn.execute("ROLLBACK")
                raise

    async def expire_memory(
        self,
        character_id: str,
        memory_id: int,
        valid_to: str,
        updated_at: str,
    ) -> MemoryOut | None:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute(
                """
                UPDATE memories SET valid_to = ?, updated_at = ?
                WHERE id = ? AND character_id = ?
                """,
                (valid_to, updated_at, memory_id, character_id),
            )
            await conn.commit()
            cur = await conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m WHERE m.id = ? AND m.character_id = ?
                """,
                (memory_id, character_id),
            )
            row = await cur.fetchone()
            return _row_to_memory(row) if row else None

    async def get_memory(self, character_id: str, memory_id: int) -> MemoryOut | None:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m WHERE m.id = ? AND m.character_id = ?
                """,
                (memory_id, character_id),
            )
            row = await cur.fetchone()
            return _row_to_memory(row) if row else None

    async def update_memory(
        self,
        character_id: str,
        memory_id: int,
        *,
        content: str | None = None,
        scope: str | None = None,
        mem_type: str | None = None,
        importance: float | None = None,
        event_at: str | None = None,
        valid_to: str | None = None,
        status: str | None = None,
        updated_at: str,
    ) -> MemoryOut | None:
        """在单事务内按状态机约束执行原地微调；若修改了正文，追加一条 manual 修正来源以保持证据链一致。"""
        if status is not None and status not in ("active", "archived"):
            raise ValueError(f"Unsupported target status for PATCH: {status}")

        async with aiosqlite.connect(self.db.db_path, isolation_level=None) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cur = await conn.execute(
                    "SELECT id, status, content FROM memories WHERE id = ? AND character_id = ?",
                    (memory_id, character_id),
                )
                existing = await cur.fetchone()
                if existing is None:
                    await conn.execute("ROLLBACK")
                    return None
                if existing["status"] not in ("active", "archived"):
                    raise ValueError(
                        f"Memory {memory_id} in status '{existing['status']}' cannot be edited directly"
                    )

                sets: list[str] = ["updated_at = ?"]
                params: list = [updated_at]
                content_changed = False
                new_content_clean = ""
                if content is not None:
                    new_content_clean = content.strip()
                    sets.append("content = ?")
                    params.append(new_content_clean)
                    content_changed = new_content_clean != (existing["content"] or "")
                if scope is not None:
                    sets.append("scope = ?")
                    params.append(scope)
                if mem_type is not None:
                    sets.append("mem_type = ?")
                    params.append(mem_type)
                if importance is not None:
                    sets.append("importance = ?")
                    params.append(max(0.0, min(1.0, float(importance))))
                if event_at is not None:
                    sets.append("event_at = ?")
                    params.append(event_at.strip())
                if valid_to is not None:
                    sets.append("valid_to = ?")
                    params.append(valid_to.strip())
                if status is not None:
                    sets.append("status = ?")
                    params.append(status)

                params.extend([memory_id, character_id])
                upd = await conn.execute(
                    f"""
                    UPDATE memories
                    SET {', '.join(sets)}
                    WHERE id = ? AND character_id = ? AND status IN ('active', 'archived')
                    """,
                    params,
                )
                if upd.rowcount != 1:
                    raise ValueError(f"Concurrent status conflict updating memory {memory_id}")

                if content_changed:
                    await conn.execute(
                        """
                        INSERT OR IGNORE INTO memory_sources (
                            memory_id, character_id, source_type, source_ref,
                            evidence_level, observed_at, snippet, metadata_json, created_at
                        )
                        VALUES (?, ?, 'manual', ?, 'direct_statement', ?, ?, ?, ?)
                        """,
                        (
                            memory_id,
                            character_id,
                            f"manual:patch:{memory_id}:{updated_at}",
                            updated_at,
                            new_content_clean[:300],
                            json.dumps({"edit_type": "in_place_patch"}, ensure_ascii=False),
                            updated_at,
                        ),
                    )
                await conn.execute("COMMIT")
            except Exception:
                await conn.execute("ROLLBACK")
                raise

            cur2 = await conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m WHERE m.id = ? AND m.character_id = ?
                """,
                (memory_id, character_id),
            )
            row = await cur2.fetchone()
            return _row_to_memory(row) if row else None

    async def resolve_disputed_memory_atomic(
        self,
        character_id: str,
        memory_id: int,
        resolution: str,
        updated_at: str,
    ) -> MemoryOut | None:
        """在单个 BEGIN IMMEDIATE 事务内原子裁决 disputed 冲突：keep_this 或 keep_both。"""
        if resolution not in ("keep_this", "keep_both"):
            raise ValueError(f"Unsupported resolution: {resolution}")

        async with aiosqlite.connect(self.db.db_path, isolation_level=None) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cur = await conn.execute(
                    "SELECT id, status, metadata_json FROM memories WHERE id = ? AND character_id = ?",
                    (memory_id, character_id),
                )
                row = await cur.fetchone()
                if row is None:
                    await conn.execute("ROLLBACK")
                    return None
                if row["status"] != "disputed":
                    raise ValueError(
                        f"Memory {memory_id} is not disputed (status={row['status']})"
                    )

                try:
                    meta = json.loads(row["metadata_json"] or "{}")
                    if not isinstance(meta, dict):
                        meta = {}
                except Exception:
                    meta = {}
                peer_ids = [int(pid) for pid in (meta.get("conflict_with") or []) if str(pid).isdigit()]
                meta.pop("conflict_with", None)
                meta.pop("conflict_reason", None)
                meta["resolved_at"] = updated_at
                meta["resolution"] = resolution

                upd_self = await conn.execute(
                    """
                    UPDATE memories
                    SET status = 'active', metadata_json = ?, updated_at = ?
                    WHERE id = ? AND character_id = ? AND status = 'disputed'
                    """,
                    (json.dumps(meta, ensure_ascii=False), updated_at, memory_id, character_id),
                )
                if upd_self.rowcount != 1:
                    raise ValueError(f"Concurrent resolve conflict on memory {memory_id}")

                for pid in peer_ids:
                    pcur = await conn.execute(
                        "SELECT id, status, metadata_json FROM memories WHERE id = ? AND character_id = ?",
                        (pid, character_id),
                    )
                    prow = await pcur.fetchone()
                    if prow is None or prow["status"] == "deleted":
                        continue
                    try:
                        pmeta = json.loads(prow["metadata_json"] or "{}")
                        if not isinstance(pmeta, dict):
                            pmeta = {}
                    except Exception:
                        pmeta = {}
                    remaining = [x for x in (pmeta.get("conflict_with") or []) if x != memory_id]
                    if remaining:
                        pmeta["conflict_with"] = remaining
                    else:
                        pmeta.pop("conflict_with", None)
                        pmeta.pop("conflict_reason", None)
                    pmeta["resolved_at"] = updated_at

                    if resolution == "keep_this":
                        new_peer_status = "superseded" if prow["status"] == "disputed" else prow["status"]
                    else:
                        new_peer_status = "active" if (prow["status"] == "disputed" and not remaining) else prow["status"]

                    await conn.execute(
                        """
                        UPDATE memories
                        SET status = ?, metadata_json = ?, updated_at = ?
                        WHERE id = ? AND character_id = ?
                        """,
                        (new_peer_status, json.dumps(pmeta, ensure_ascii=False), updated_at, pid, character_id),
                    )

                await conn.execute("COMMIT")
            except Exception:
                await conn.execute("ROLLBACK")
                raise

            cur2 = await conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m WHERE m.id = ? AND m.character_id = ?
                """,
                (memory_id, character_id),
            )
            out_row = await cur2.fetchone()
            return _row_to_memory(out_row) if out_row else None

    async def delete_memory(
        self,
        character_id: str,
        memory_id: int,
        hard: bool = False,
        updated_at: str = "",
    ) -> bool:
        """删除单条记忆：默认软删（status='deleted'）；hard=True 时单事务物理清理 memories 与 memory_sources（触发 FTS5 同步删除）。"""
        ts = updated_at or datetime.now(timezone.utc).isoformat()
        if not hard:
            async with self.db.connect() as conn:
                cur = await conn.execute(
                    """
                    UPDATE memories SET status = 'deleted', updated_at = ?
                    WHERE id = ? AND character_id = ? AND status != 'deleted'
                    """,
                    (ts, memory_id, character_id),
                )
                await conn.commit()
                return cur.rowcount > 0

        async with aiosqlite.connect(self.db.db_path, isolation_level=None) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cur = await conn.execute(
                    "SELECT id FROM memories WHERE id = ? AND character_id = ?",
                    (memory_id, character_id),
                )
                if await cur.fetchone() is None:
                    await conn.execute("ROLLBACK")
                    return False

                # P1-04(1): 清理指向该记忆的 supersedes_id 悬空外键引用
                child_cur = await conn.execute(
                    "SELECT id, metadata_json FROM memories WHERE character_id = ? AND supersedes_id = ?",
                    (character_id, memory_id),
                )
                for crow in await child_cur.fetchall():
                    try:
                        cmeta = json.loads(crow["metadata_json"] or "{}")
                        if not isinstance(cmeta, dict):
                            cmeta = {}
                    except Exception:
                        cmeta = {}
                    cmeta["superseded_deleted"] = True
                    await conn.execute(
                        """
                        UPDATE memories
                        SET supersedes_id = NULL, metadata_json = ?, updated_at = ?
                        WHERE id = ? AND character_id = ?
                        """,
                        (json.dumps(cmeta, ensure_ascii=False), ts, crow["id"], character_id),
                    )

                # P1-04(2): 清理同角色 disputed 冲突对端中的悬空 conflict_with 引用；若无剩余冲突对端则恢复 active
                peer_cur = await conn.execute(
                    """
                    SELECT id, status, metadata_json FROM memories
                    WHERE character_id = ? AND id != ? AND status = 'disputed'
                    """,
                    (character_id, memory_id),
                )
                for prow in await peer_cur.fetchall():
                    try:
                        pmeta = json.loads(prow["metadata_json"] or "{}")
                        if not isinstance(pmeta, dict):
                            pmeta = {}
                    except Exception:
                        pmeta = {}
                    conflicts = list(pmeta.get("conflict_with") or [])
                    if memory_id not in conflicts:
                        continue
                    remaining = [x for x in conflicts if x != memory_id]
                    if remaining:
                        pmeta["conflict_with"] = remaining
                        new_status = prow["status"]
                    else:
                        pmeta.pop("conflict_with", None)
                        pmeta.pop("conflict_reason", None)
                        pmeta["resolved_at"] = ts
                        pmeta["resolution"] = "peer_deleted"
                        new_status = "active"
                    await conn.execute(
                        """
                        UPDATE memories
                        SET status = ?, metadata_json = ?, updated_at = ?
                        WHERE id = ? AND character_id = ?
                        """,
                        (new_status, json.dumps(pmeta, ensure_ascii=False), ts, prow["id"], character_id),
                    )

                await conn.execute(
                    "DELETE FROM memory_sources WHERE memory_id = ? AND character_id = ?",
                    (memory_id, character_id),
                )
                await conn.execute(
                    "DELETE FROM memories WHERE id = ? AND character_id = ?",
                    (memory_id, character_id),
                )
                await conn.execute("COMMIT")
                return True
            except Exception:
                await conn.execute("ROLLBACK")
                raise

    async def supersede_memory_atomic(
        self,
        character_id: str,
        old_memory_id: int,
        *,
        mem_type: str,
        content: str,
        created_at: str,
        scope: str,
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
        metadata: dict | None = None,
    ) -> MemoryOut:
        """在显式 BEGIN IMMEDIATE 写事务内校验归属与状态、创建新记忆并条件更新旧记忆，防止并发双写。"""
        meta_json = json.dumps(metadata or {}, ensure_ascii=False)
        async with aiosqlite.connect(self.db.db_path, isolation_level=None) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cur = await conn.execute(
                    "SELECT id, character_id, status FROM memories WHERE id = ? AND character_id = ?",
                    (old_memory_id, character_id),
                )
                old_row = await cur.fetchone()
                if old_row is None:
                    raise ValueError(
                        f"Target memory {old_memory_id} not found for character '{character_id}'"
                    )
                if old_row["status"] != "active":
                    raise ValueError(
                        f"Target memory {old_memory_id} is not active (status={old_row['status']})"
                    )

                upd_cur = await conn.execute(
                    """
                    UPDATE memories
                    SET status = 'superseded',
                        valid_to = CASE WHEN valid_to = '' AND ? != '' THEN ? ELSE valid_to END,
                        updated_at = ?
                    WHERE id = ? AND character_id = ? AND status = 'active'
                    """,
                    (valid_from, valid_from, created_at, old_memory_id, character_id),
                )
                if upd_cur.rowcount != 1:
                    raise ValueError(
                        f"Concurrent supersede conflict on memory {old_memory_id}"
                    )

                eff_valid_from = valid_from
                cursor = await conn.execute(
                    """
                    INSERT INTO memories (
                        character_id, scope, mem_type, content,
                        event_at, valid_from, valid_to, observed_at,
                        source_type, source_ref, attribution, evidence_level,
                        confidence, importance, status, supersedes_id,
                        metadata_json, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)
                    """,
                    (
                        character_id,
                        scope,
                        mem_type,
                        content,
                        event_at,
                        eff_valid_from,
                        valid_to,
                        observed_at or created_at,
                        source_type,
                        source_ref,
                        attribution,
                        evidence_level,
                        float(confidence),
                        float(importance),
                        old_memory_id,
                        meta_json,
                        created_at,
                        created_at,
                    ),
                )
                new_id = cursor.lastrowid
                await conn.execute(
                    """
                    INSERT OR IGNORE INTO memory_sources (
                        memory_id, character_id, source_type, source_ref,
                        evidence_level, observed_at, snippet, metadata_json, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id,
                        character_id,
                        source_type or "legacy",
                        source_ref or "",
                        evidence_level or "inference",
                        observed_at or created_at,
                        content[:300],
                        meta_json,
                        created_at,
                    ),
                )
                await conn.execute("COMMIT")
            except Exception:
                await conn.execute("ROLLBACK")
                raise

            cur2 = await conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m WHERE m.id = ?
                """,
                (new_id,),
            )
            new_row = await cur2.fetchone()
            return _row_to_memory(new_row)

    async def create_disputed_pair_atomic(
        self,
        character_id: str,
        existing_memory_id: int,
        *,
        mem_type: str,
        content: str,
        created_at: str,
        scope: str,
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
        metadata: dict | None = None,
        reason: str = "",
    ) -> MemoryOut:
        """在单个 BEGIN IMMEDIATE 事务内原子完成：校验旧记录归属、写入 disputed 新记录及其来源、双向记录 conflict_with。"""
        async with aiosqlite.connect(self.db.db_path, isolation_level=None) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            try:
                cur = await conn.execute(
                    "SELECT id, status, metadata_json FROM memories WHERE id = ? AND character_id = ?",
                    (existing_memory_id, character_id),
                )
                old_row = await cur.fetchone()
                if old_row is None:
                    raise ValueError(
                        f"Target memory {existing_memory_id} not found for character '{character_id}'"
                    )
                if old_row["status"] in ("deleted", "superseded"):
                    raise ValueError(
                        f"Target memory {existing_memory_id} cannot be disputed (status={old_row['status']})"
                    )

                new_meta = dict(metadata or {})
                new_conflicts = list(new_meta.get("conflict_with") or [])
                if existing_memory_id not in new_conflicts:
                    new_conflicts.append(existing_memory_id)
                new_meta["conflict_with"] = new_conflicts
                if reason:
                    new_meta["conflict_reason"] = reason[:200]
                new_meta_json = json.dumps(new_meta, ensure_ascii=False)

                cursor = await conn.execute(
                    """
                    INSERT INTO memories (
                        character_id, scope, mem_type, content,
                        event_at, valid_from, valid_to, observed_at,
                        source_type, source_ref, attribution, evidence_level,
                        confidence, importance, status, supersedes_id,
                        metadata_json, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'disputed', NULL, ?, ?, ?)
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
                        new_meta_json,
                        created_at,
                        created_at,
                    ),
                )
                new_id = cursor.lastrowid

                await conn.execute(
                    """
                    INSERT OR IGNORE INTO memory_sources (
                        memory_id, character_id, source_type, source_ref,
                        evidence_level, observed_at, snippet, metadata_json, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_id,
                        character_id,
                        source_type or "legacy",
                        source_ref or "",
                        evidence_level or "inference",
                        observed_at or created_at,
                        content[:300],
                        new_meta_json,
                        created_at,
                    ),
                )

                try:
                    old_meta = json.loads(old_row["metadata_json"] or "{}")
                    if not isinstance(old_meta, dict):
                        old_meta = {}
                except Exception:
                    old_meta = {}
                old_conflicts = list(old_meta.get("conflict_with") or [])
                if new_id not in old_conflicts:
                    old_conflicts.append(new_id)
                old_meta["conflict_with"] = old_conflicts
                if reason:
                    old_meta["conflict_reason"] = reason[:200]

                await conn.execute(
                    """
                    UPDATE memories
                    SET status = 'disputed', metadata_json = ?, updated_at = ?
                    WHERE id = ? AND character_id = ?
                    """,
                    (json.dumps(old_meta, ensure_ascii=False), created_at, existing_memory_id, character_id),
                )
                await conn.execute("COMMIT")
            except Exception:
                await conn.execute("ROLLBACK")
                raise

            cur2 = await conn.execute(
                """
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m WHERE m.id = ?
                """,
                (new_id,),
            )
            new_row = await cur2.fetchone()
            return _row_to_memory(new_row)

    async def recall_relevant(
        self,
        character_id: str,
        query: str,
        scopes: list[str] | None = None,
        statuses: tuple[str, ...] = ("active",),
        limit: int = 8,
    ) -> list[MemoryOut]:
        """仅召回与当前话题关键词真正相关的记忆；无命中时返回空列表，绝不兜底拉无关近期记忆。"""
        cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", " ", query or "").strip()
        raw_tokens = [t for t in cleaned.split() if len(t) >= 2]
        if not raw_tokens:
            return []

        # FTS5 trigram 词项（优先完整词及 3 字切词，包含句尾 3 字以覆盖中文末尾核心实体）
        fts_tokens: list[str] = []
        for t in raw_tokens:
            if len(t) >= 3:
                fts_tokens.append(t)
                if len(t) > 6:
                    fts_tokens.extend(t[i : i + 3] for i in range(0, min(len(t) - 2, 16), 2))
                    tail3 = t[-3:]
                    if tail3 not in fts_tokens:
                        fts_tokens.append(tail3)

        # LIKE 兜底词项：对无空格中文短语补充 2 字切分（剔除常见口语虚词，避免误召回；覆盖句尾核心名词）
        stop_bigrams = {
            "今天", "明天", "昨天", "现在", "最近", "怎么", "什么", "哪里", "为什么",
            "一下", "一点", "这个", "那个", "觉得", "感觉", "可以", "有没有", "是不是",
            "你好", "在吗", "干嘛", "外面", "时候", "因为", "所以", "但是", "如果",
        }
        like_tokens: list[str] = []
        for t in raw_tokens:
            if t not in stop_bigrams and t not in like_tokens:
                like_tokens.append(t)
            if len(t) >= 4 and re.fullmatch(r"[\u4e00-\u9fff]+", t):
                # 优先确保句尾 2 字核心词不被截断
                tail2 = t[-2:]
                if tail2 not in stop_bigrams and tail2 not in like_tokens:
                    like_tokens.append(tail2)
                for i in range(0, min(len(t) - 1, 14)):
                    bg = t[i : i + 2]
                    if bg not in stop_bigrams and bg not in like_tokens:
                        like_tokens.append(bg)
        like_tokens = like_tokens[:14]

        scope_sql = ""
        scope_params: list = []
        if scopes:
            placeholders = ",".join(["?"] * len(scopes))
            scope_sql = f" AND m.scope IN ({placeholders})"
            scope_params = list(scopes)

        status_placeholders = ",".join(["?"] * len(statuses))
        status_sql = f" AND m.status IN ({status_placeholders})"
        status_params = list(statuses)

        now_iso = datetime.now(timezone.utc).isoformat()
        valid_sql = " AND (m.valid_to = '' OR m.valid_to >= ?)"

        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            rows: list[aiosqlite.Row] = []

            if self.db.fts_enabled and fts_tokens:
                fts_terms = [f'"{t}"' for t in dict.fromkeys(fts_tokens)][:6]
                if fts_terms:
                    match_expr = " OR ".join(fts_terms)
                    try:
                        cur = await conn.execute(
                            f"""
                            SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                            FROM memories m
                            JOIN memories_fts f ON m.id = f.rowid
                            WHERE m.character_id = ? {status_sql} {scope_sql} {valid_sql} AND memories_fts MATCH ?
                            ORDER BY bm25(memories_fts), m.importance DESC, m.id DESC
                            LIMIT ?
                            """,
                            [character_id] + status_params + scope_params + [now_iso, match_expr, limit * 2],
                        )
                        rows = await cur.fetchall()
                    except aiosqlite.OperationalError:
                        rows = []

            if not rows and like_tokens:
                like_clauses = " OR ".join(["m.content LIKE ?"] * len(like_tokens))
                params: list = (
                    [character_id]
                    + status_params
                    + scope_params
                    + [now_iso]
                    + [f"%{t}%" for t in like_tokens]
                    + [limit * 2]
                )
                cur = await conn.execute(
                    f"""
                    SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                    FROM memories m
                    WHERE m.character_id = ? {status_sql} {scope_sql} {valid_sql} AND ({like_clauses})
                    ORDER BY m.importance DESC, m.confidence DESC, m.id DESC
                    LIMIT ?
                    """,
                    params,
                )
                rows = await cur.fetchall()

            return [_row_to_memory(r) for r in rows[:limit]]

    async def recall_profile(
        self,
        character_id: str,
        scopes: tuple[str, ...] = ("user", "self"),
        min_importance: float = 0.9,
        limit: int = 2,
    ) -> list[MemoryOut]:
        """克制型常驻 Profile 召回：仅返回多来源印证(source_count>=2)或极高重要性直接陈述的稳定偏好/事实。"""
        scope_placeholders = ",".join(["?"] * len(scopes))
        now_iso = datetime.now(timezone.utc).isoformat()
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                f"""
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m
                WHERE m.character_id = ?
                  AND m.status = 'active'
                  AND (m.valid_to = '' OR m.valid_to >= ?)
                  AND m.scope IN ({scope_placeholders})
                  AND m.mem_type IN ('fact', 'preference', 'relationship')
                  AND (
                      (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) >= 2
                      OR (m.importance >= ? AND m.evidence_level IN ('direct_statement', 'subtitle'))
                  )
                ORDER BY source_count DESC, m.importance DESC, m.confidence DESC, m.id DESC
                LIMIT ?
                """,
                [character_id, now_iso] + list(scopes) + [float(min_importance), limit],
            )
            rows = await cur.fetchall()
            return [_row_to_memory(r) for r in rows]

    async def recall_memories(
        self,
        character_id: str,
        query: str,
        scopes: list[str] | None = None,
        statuses: tuple[str, ...] = ("active",),
        limit: int = 8,
    ) -> list[MemoryOut]:
        return await self.recall_relevant(
            character_id=character_id,
            query=query,
            scopes=scopes,
            statuses=statuses,
            limit=limit,
        )

    async def search_memories(
        self,
        character_id: str,
        query: str,
        limit: int = 5,
    ) -> list[MemoryOut]:
        return await self.recall_relevant(character_id, query, limit=limit)

    async def list_memories(
        self,
        character_id: str,
        limit: int = 20,
        scope: str | None = None,
        status: str | None = "active",
        query: str | None = None,
    ) -> list[MemoryOut]:
        clauses = ["m.character_id = ?"]
        params: list = [character_id]
        if scope:
            clauses.append("m.scope = ?")
            params.append(scope)
        if status == "all":
            clauses.append("m.status != 'deleted'")
        elif status:
            clauses.append("m.status = ?")
            params.append(status)
        if query and query.strip():
            clauses.append("m.content LIKE ?")
            params.append(f"%{query.strip()}%")
        params.append(limit)
        where_sql = " AND ".join(clauses)
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                f"""
                SELECT m.*, (SELECT COUNT(*) FROM memory_sources ms WHERE ms.memory_id = m.id) AS source_count
                FROM memories m
                WHERE {where_sql}
                ORDER BY m.id DESC LIMIT ?
                """,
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
        memory_status: str = "completed",
        raw_text: str = "",
    ) -> SurfItemOut:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute(
                """
                INSERT OR IGNORE INTO surf_items (
                    character_id, source_type, item_key, title, url,
                    author, author_uid, source_account_role, evidence_level, published_at,
                    memory_status, raw_text, summary, shared, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    memory_status,
                    (raw_text or "")[:2000],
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

    async def update_surf_item_memory_status(self, item_id: int, memory_status: str) -> None:
        async with self.db.connect() as conn:
            await conn.execute(
                "UPDATE surf_items SET memory_status = ? WHERE id = ?",
                (memory_status, item_id),
            )
            await conn.commit()

    async def update_surf_item_digest(
        self,
        item_id: int,
        summary: str,
        memory_status: str,
        evidence_level: str | None = None,
    ) -> SurfItemOut | None:
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute(
                """
                UPDATE surf_items
                SET summary = ?, memory_status = ?, evidence_level = COALESCE(?, evidence_level)
                WHERE id = ?
                """,
                (summary, memory_status, evidence_level, item_id),
            )
            await conn.commit()
            cur = await conn.execute("SELECT * FROM surf_items WHERE id = ?", (item_id,))
            row = await cur.fetchone()
            return _row_to_surf_item(row) if row else None

    async def record_surf_retry_failure(
        self,
        item_id: int,
        attempt_at: str,
        next_retry_at: str,
        max_retries: int = 3,
    ) -> SurfItemOut | None:
        """记录一次重试失败：递增 retry_count，设置退避时间；达到最大重试次数后转入 exhausted。"""
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute(
                """
                UPDATE surf_items
                SET retry_count = retry_count + 1,
                    last_attempt_at = ?,
                    next_retry_at = CASE WHEN retry_count + 1 >= ? THEN '' ELSE ? END,
                    memory_status = CASE WHEN retry_count + 1 >= ? THEN 'exhausted' ELSE 'failed' END
                WHERE id = ?
                """,
                (attempt_at, max_retries, next_retry_at, max_retries, item_id),
            )
            await conn.commit()
            cur = await conn.execute("SELECT * FROM surf_items WHERE id = ?", (item_id,))
            row = await cur.fetchone()
            return _row_to_surf_item(row) if row else None

    async def list_retryable_surf_items(
        self,
        character_id: str,
        limit: int = 2,
        now_iso: str | None = None,
        max_retries: int = 3,
    ) -> list[SurfItemOut]:
        """公平调度可重试的冲浪记录：过滤退避期与超限项，优先处理重试次数少且等待最久的记录，防止队列饥饿。"""
        ts = now_iso or datetime.now(timezone.utc).isoformat()
        async with self.db.connect() as conn:
            conn.row_factory = aiosqlite.Row
            cur = await conn.execute(
                """
                SELECT * FROM surf_items
                WHERE character_id = ?
                  AND memory_status IN ('failed', 'pending')
                  AND retry_count < ?
                  AND (next_retry_at = '' OR next_retry_at <= ?)
                ORDER BY retry_count ASC,
                         CASE WHEN last_attempt_at = '' THEN 0 ELSE 1 END ASC,
                         last_attempt_at ASC,
                         id ASC
                LIMIT ?
                """,
                (character_id, max_retries, ts, limit),
            )
            rows = await cur.fetchall()
            return [_row_to_surf_item(r) for r in rows]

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
