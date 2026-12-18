from pathlib import Path
import aiosqlite


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    character_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    group_id TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'chat',
    emotion TEXT NOT NULL DEFAULT '',
    link_card TEXT NOT NULL DEFAULT '',
    audio_path TEXT,
    audio_status TEXT NOT NULL DEFAULT 'none',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_char_created
ON messages(character_id, id DESC);

CREATE TABLE IF NOT EXISTS life_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    character_id TEXT NOT NULL,
    log_date TEXT NOT NULL,
    time_label TEXT NOT NULL,
    mood TEXT NOT NULL,
    activity TEXT NOT NULL,
    content TEXT NOT NULL,
    weather_snapshot TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_life_logs_char_date
ON life_logs(character_id, log_date, id ASC);

CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    character_id TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'unknown',
    mem_type TEXT NOT NULL,
    content TEXT NOT NULL,
    event_at TEXT NOT NULL DEFAULT '',
    valid_from TEXT NOT NULL DEFAULT '',
    valid_to TEXT NOT NULL DEFAULT '',
    observed_at TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'legacy',
    source_ref TEXT NOT NULL DEFAULT '',
    attribution TEXT NOT NULL DEFAULT 'unknown',
    evidence_level TEXT NOT NULL DEFAULT 'inference',
    confidence REAL NOT NULL DEFAULT 0.6,
    importance REAL NOT NULL DEFAULT 0.5,
    status TEXT NOT NULL DEFAULT 'active',
    supersedes_id INTEGER,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_memories_char_created
ON memories(character_id, id DESC);

CREATE TABLE IF NOT EXISTS app_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS surf_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    character_id TEXT NOT NULL,
    source_type TEXT NOT NULL,
    item_key TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    author_uid TEXT NOT NULL DEFAULT '',
    source_account_role TEXT NOT NULL DEFAULT '',
    evidence_level TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL DEFAULT '',
    memory_status TEXT NOT NULL DEFAULT 'completed',
    raw_text TEXT NOT NULL DEFAULT '',
    retry_count INTEGER NOT NULL DEFAULT 0,
    last_attempt_at TEXT NOT NULL DEFAULT '',
    next_retry_at TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL,
    shared INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(character_id, item_key)
);

CREATE INDEX IF NOT EXISTS idx_surf_items_char_created
ON surf_items(character_id, id DESC);

CREATE TABLE IF NOT EXISTS memory_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    memory_id INTEGER NOT NULL,
    character_id TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source_ref TEXT NOT NULL DEFAULT '',
    evidence_level TEXT NOT NULL DEFAULT 'inference',
    observed_at TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    UNIQUE(memory_id, source_type, source_ref)
);

CREATE INDEX IF NOT EXISTS idx_memory_sources_mem ON memory_sources(memory_id);
CREATE INDEX IF NOT EXISTS idx_memory_sources_char ON memory_sources(character_id, source_type, source_ref);
"""

FTS_TRIGRAM_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts
USING fts5(content, character_id UNINDEXED, content='memories', content_rowid='id', tokenize='trigram');

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, content, character_id) VALUES (new.id, new.content, new.character_id);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, character_id) VALUES ('delete', old.id, old.content, old.character_id);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, character_id) VALUES ('delete', old.id, old.content, old.character_id);
    INSERT INTO memories_fts(rowid, content, character_id) VALUES (new.id, new.content, new.character_id);
END;
"""


class Database:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.fts_enabled = False

    async def init(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(SCHEMA_SQL)
            # 平滑迁移已有数据库：messages 表
            cur = await db.execute("PRAGMA table_info(messages)")
            cols = {row[1] for row in await cur.fetchall()}
            if "emotion" not in cols:
                await db.execute("ALTER TABLE messages ADD COLUMN emotion TEXT NOT NULL DEFAULT ''")
            if "link_card" not in cols:
                await db.execute("ALTER TABLE messages ADD COLUMN link_card TEXT NOT NULL DEFAULT ''")

            # 平滑迁移已有数据库：memories 表（M0 结构化记忆字段）
            cur = await db.execute("PRAGMA table_info(memories)")
            mem_cols = {row[1] for row in await cur.fetchall()}
            mem_migrations = [
                ("scope", "TEXT NOT NULL DEFAULT 'unknown'"),
                ("event_at", "TEXT NOT NULL DEFAULT ''"),
                ("valid_from", "TEXT NOT NULL DEFAULT ''"),
                ("valid_to", "TEXT NOT NULL DEFAULT ''"),
                ("observed_at", "TEXT NOT NULL DEFAULT ''"),
                ("source_type", "TEXT NOT NULL DEFAULT 'legacy'"),
                ("source_ref", "TEXT NOT NULL DEFAULT ''"),
                ("attribution", "TEXT NOT NULL DEFAULT 'unknown'"),
                ("evidence_level", "TEXT NOT NULL DEFAULT 'inference'"),
                ("confidence", "REAL NOT NULL DEFAULT 0.6"),
                ("importance", "REAL NOT NULL DEFAULT 0.5"),
                ("status", "TEXT NOT NULL DEFAULT 'active'"),
                ("supersedes_id", "INTEGER"),
                ("metadata_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("updated_at", "TEXT NOT NULL DEFAULT ''"),
            ]
            for col_name, col_def in mem_migrations:
                if col_name not in mem_cols:
                    await db.execute(f"ALTER TABLE memories ADD COLUMN {col_name} {col_def}")
            await db.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_memories_char_scope_status
                ON memories(character_id, scope, status, id DESC)
                """
            )

            # 平滑迁移已有数据库：surf_items 表（M1 来源元数据字段）
            cur = await db.execute("PRAGMA table_info(surf_items)")
            surf_cols = {row[1] for row in await cur.fetchall()}
            surf_migrations = [
                ("author_uid", "TEXT NOT NULL DEFAULT ''"),
                ("source_account_role", "TEXT NOT NULL DEFAULT ''"),
                ("evidence_level", "TEXT NOT NULL DEFAULT ''"),
                ("published_at", "TEXT NOT NULL DEFAULT ''"),
                ("memory_status", "TEXT NOT NULL DEFAULT 'completed'"),
                ("raw_text", "TEXT NOT NULL DEFAULT ''"),
                ("retry_count", "INTEGER NOT NULL DEFAULT 0"),
                ("last_attempt_at", "TEXT NOT NULL DEFAULT ''"),
                ("next_retry_at", "TEXT NOT NULL DEFAULT ''"),
            ]
            for col_name, col_def in surf_migrations:
                if col_name not in surf_cols:
                    await db.execute(f"ALTER TABLE surf_items ADD COLUMN {col_name} {col_def}")

            try:
                cur = await db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='memories_fts' LIMIT 1"
                )
                fts_existed = (await cur.fetchone()) is not None
                await db.executescript(FTS_TRIGRAM_SQL)
                if not fts_existed:
                    await db.execute("INSERT INTO memories_fts(memories_fts) VALUES('rebuild')")
                self.fts_enabled = True
            except aiosqlite.OperationalError:
                self.fts_enabled = False

            # M3-A 幂等历史回填：为尚无 memory_sources 记录的旧记忆补写初始来源
            await db.execute(
                """
                INSERT OR IGNORE INTO memory_sources (
                    memory_id, character_id, source_type, source_ref,
                    evidence_level, observed_at, snippet, metadata_json, created_at
                )
                SELECT
                    m.id,
                    m.character_id,
                    COALESCE(NULLIF(m.source_type, ''), 'legacy'),
                    COALESCE(m.source_ref, ''),
                    COALESCE(NULLIF(m.evidence_level, ''), 'inference'),
                    COALESCE(NULLIF(m.observed_at, ''), m.created_at),
                    m.content,
                    COALESCE(NULLIF(m.metadata_json, ''), '{}'),
                    m.created_at
                FROM memories m
                WHERE NOT EXISTS (
                    SELECT 1 FROM memory_sources ms WHERE ms.memory_id = m.id
                )
                """
            )
            await db.commit()

    def connect(self) -> aiosqlite.Connection:
        conn = aiosqlite.connect(self.db_path)
        return conn
