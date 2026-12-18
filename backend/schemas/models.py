from typing import Literal
from pydantic import BaseModel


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


class MemoryOut(BaseModel):
    id: int
    character_id: str
    mem_type: Literal["daily_summary", "fact"]
    content: str
    created_at: str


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
