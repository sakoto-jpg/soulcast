from typing import Any, Literal
from pydantic import BaseModel, Field

MemoryScope = Literal["self", "user", "shared", "external_perception", "unknown"]
MemoryType = Literal["episode", "fact", "preference", "relationship", "observation", "daily_summary"]
MemoryStatus = Literal["active", "superseded", "disputed", "archived", "deleted"]
EvidenceLevel = Literal[
    "direct_statement",
    "subtitle",
    "official_summary",
    "metadata",
    "audience_comment",
    "inference",
]


class LinkCardOut(BaseModel):
    title: str
    url: str
    author: str = ""
    tag: str = "B站"


class MessageOut(BaseModel):
    id: int
    character_id: str
    role: Literal["user", "assistant"]
    content: str
    group_id: str
    source: Literal["chat", "proactive_life", "proactive_surf"] = "chat"
    emotion: str = ""
    link_card: LinkCardOut | None = None
    audio_url: str | None = None
    audio_status: Literal["none", "pending", "ready", "failed"] = "none"
    created_at: str


class SurfItemOut(BaseModel):
    id: int
    character_id: str
    source_type: Literal["self_video", "self_replay", "self_dynamic", "self_search"]
    item_key: str
    title: str
    url: str
    author: str = ""
    author_uid: str = ""
    source_account_role: str = ""
    evidence_level: str = ""
    published_at: str = ""
    memory_status: Literal["pending", "completed", "failed", "exhausted"] = "completed"
    raw_text: str = ""
    retry_count: int = 0
    last_attempt_at: str = ""
    next_retry_at: str = ""
    summary: str
    shared: bool = False
    created_at: str


class LifeLogOut(BaseModel):
    id: int
    character_id: str
    log_date: str
    time_label: str
    mood: str
    activity: str
    content: str
    weather_snapshot: str
    created_at: str


class MemoryCandidate(BaseModel):
    scope: MemoryScope = "unknown"
    mem_type: MemoryType = "fact"
    content: str
    event_at: str = ""
    valid_from: str = ""
    valid_to: str = ""
    observed_at: str = ""
    source_type: str = "legacy"
    source_ref: str = ""
    attribution: str = "unknown"
    evidence_level: EvidenceLevel = "inference"
    confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    importance: float = Field(default=0.5, ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MemorySourceOut(BaseModel):
    id: int
    memory_id: int
    character_id: str
    source_type: str
    source_ref: str = ""
    evidence_level: EvidenceLevel = "inference"
    observed_at: str = ""
    snippet: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class MemoryOut(BaseModel):
    id: int
    character_id: str
    scope: MemoryScope = "unknown"
    mem_type: MemoryType = "fact"
    content: str
    event_at: str = ""
    valid_from: str = ""
    valid_to: str = ""
    observed_at: str = ""
    source_type: str = "legacy"
    source_ref: str = ""
    attribution: str = "unknown"
    evidence_level: EvidenceLevel = "inference"
    confidence: float = 0.6
    importance: float = 0.5
    status: MemoryStatus = "active"
    supersedes_id: int | None = None
    source_count: int = 1
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str = ""


class CharacterSummaryOut(BaseModel):
    id: str
    name: str
    avatar: str
    tts_configured: bool
    last_message: str = ""
    last_message_at: str = ""
    activity: str = "在线中"
    mood: str = ""


class CharacterStatusOut(BaseModel):
    id: str
    name: str
    avatar: str
    city: str
    weather: str
    activity: str
    mood: str
    tts_enabled: bool
    tts_configured: bool = True
    corrections_count: int
