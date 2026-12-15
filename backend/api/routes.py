from pathlib import Path
from typing import Any
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError
import yaml
from backend.core.prompt_builder import get_now
from backend.core.runtime_config import (
    GlobalSettingsOut,
    GlobalSettingsUpdate,
    save_global_settings,
)
from backend.schemas.character import CharacterMeta, TTSConfig
from backend.schemas.models import (
    CharacterStatusOut,
    CharacterSummaryOut,
    LifeLogOut,
    MemoryOut,
    MessageOut,
)

router = APIRouter(prefix="/api")


class SendMessageIn(BaseModel):
    content: str
    character_id: str | None = None


class TriggerLifeIn(BaseModel):
    character_id: str | None = None
    allow_proactive: bool = True
    force_proactive: bool = False


class ToggleTTSIn(BaseModel):
    enabled: bool


class CharacterConfigUpdateIn(BaseModel):
    raw_yaml: str | None = None
    meta: CharacterMeta | None = None
    tts: TTSConfig | None = None
    corrections: list[str] | None = None
    daily_routine: str | None = None
    relationship: str | None = None
    user_nickname: str | None = None


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/characters", response_model=list[CharacterSummaryOut])
async def list_characters(request: Request) -> list[CharacterSummaryOut]:
    loader = request.app.state.loader
    repo = request.app.state.repo
    items: list[CharacterSummaryOut] = []
    for cid in loader.list_ids():
        try:
            char = loader.get(cid)
            last_msg = await repo.get_last_message(cid)
            latest_log = await repo.get_latest_life_log(cid)
            items.append(
                CharacterSummaryOut(
                    id=char.meta.id,
                    name=char.meta.name,
                    avatar=char.meta.avatar,
                    tts_configured=char.tts.is_configured(),
                    last_message=last_msg.content if last_msg else "",
                    last_message_at=last_msg.created_at if last_msg else "",
                    activity=latest_log.activity if latest_log else "在线中",
                    mood=latest_log.mood if latest_log else "",
                )
            )
        except Exception:
            continue
    return items


@router.get("/status", response_model=CharacterStatusOut)
async def get_status(request: Request, character_id: str | None = None) -> CharacterStatusOut:
    cid = character_id or request.app.state.settings.default_character_id
    char = request.app.state.loader.get(cid)
    weather = await request.app.state.weather.get_summary(char.meta.location)
    latest_log = await request.app.state.repo.get_latest_life_log(cid)
    tts_on = await request.app.state.chat_service.is_tts_enabled()
    return CharacterStatusOut(
        id=char.meta.id,
        name=char.meta.name,
        avatar=char.meta.avatar,
        city=char.meta.location.city,
        weather=weather,
        activity=latest_log.activity if latest_log else "在线中",
        mood=latest_log.mood if latest_log else "平静",
        tts_enabled=tts_on,
        tts_configured=char.tts.is_configured(),
        corrections_count=len(char.corrections),
    )


@router.get("/messages", response_model=list[MessageOut])
async def list_messages(
    request: Request,
    character_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    before_id: int | None = None,
) -> list[MessageOut]:
    cid = character_id or request.app.state.settings.default_character_id
    return await request.app.state.repo.list_messages(cid, limit=limit, before_id=before_id)


@router.post("/messages", response_model=list[MessageOut])
async def send_message(request: Request, body: SendMessageIn) -> list[MessageOut]:
    cid = body.character_id or request.app.state.settings.default_character_id
    try:
        return await request.app.state.chat_service.handle_user_message(cid, body.content)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/messages/{message_id}/retry-tts", response_model=MessageOut)
async def retry_tts(request: Request, message_id: int) -> MessageOut:
    updated = await request.app.state.chat_service.retry_tts(message_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Message not found or not an assistant message")
    return updated


@router.get("/life-logs", response_model=list[LifeLogOut])
async def list_life_logs(
    request: Request,
    character_id: str | None = None,
    date: str | None = None,
) -> list[LifeLogOut]:
    cid = character_id or request.app.state.settings.default_character_id
    char = request.app.state.loader.get(cid)
    target_date = date or get_now(char.meta.timezone).strftime("%Y-%m-%d")
    return await request.app.state.repo.list_life_logs(cid, target_date)


@router.post("/life-logs/trigger", response_model=LifeLogOut)
async def trigger_life_log(request: Request, body: TriggerLifeIn) -> LifeLogOut:
    cid = body.character_id or request.app.state.settings.default_character_id
    try:
        return await request.app.state.life_engine.tick(
            cid,
            allow_proactive=body.allow_proactive,
            force_proactive=body.force_proactive,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/memories", response_model=list[MemoryOut])
async def list_memories(
    request: Request,
    character_id: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[MemoryOut]:
    cid = character_id or request.app.state.settings.default_character_id
    return await request.app.state.repo.list_memories(cid, limit=limit)


@router.post("/memories/summarize")
async def summarize_memories(request: Request, character_id: str | None = None, date: str | None = None) -> dict:
    cid = character_id or request.app.state.settings.default_character_id
    mem = await request.app.state.memory_engine.summarize_day(cid, date_str=date)
    return {"created": mem is not None, "memory": mem.model_dump() if mem else None}


@router.post("/settings/tts")
async def toggle_tts(request: Request, body: ToggleTTSIn) -> dict[str, bool]:
    await request.app.state.repo.set_state("tts_enabled", "true" if body.enabled else "false")
    if hasattr(request.app.state, "global_settings"):
        request.app.state.global_settings.tts_enabled = body.enabled
    await request.app.state.ws_manager.broadcast({"type": "tts_toggled", "data": {"enabled": body.enabled}})
    return {"enabled": body.enabled}


@router.get("/settings/global", response_model=GlobalSettingsOut)
async def get_global_settings(request: Request) -> GlobalSettingsOut:
    g = request.app.state.global_settings
    ls = request.app.state.life_scheduler
    next_runs = ls.get_next_runs() if ls is not None else {}
    return GlobalSettingsOut.from_settings(g, next_life_runs=next_runs)


@router.put("/settings/global", response_model=GlobalSettingsOut)
async def update_global_settings(request: Request, body: GlobalSettingsUpdate) -> GlobalSettingsOut:
    saved = await save_global_settings(
        request.app.state.repo,
        request.app.state.global_settings,
        body,
    )
    request.app.state.apply_global_settings(saved)
    await request.app.state.ws_manager.broadcast(
        {"type": "tts_toggled", "data": {"enabled": saved.tts_enabled}}
    )
    ls = request.app.state.life_scheduler
    next_runs = ls.get_next_runs() if ls is not None else {}
    return GlobalSettingsOut.from_settings(saved, next_life_runs=next_runs)


@router.get("/characters/{character_id}/config")
async def get_character_config(request: Request, character_id: str) -> dict[str, Any]:
    loader = request.app.state.loader
    try:
        char = loader.get(character_id)
        raw_yaml = loader.read_raw_yaml(character_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"config": char.model_dump(), "raw_yaml": raw_yaml}


@router.put("/characters/{character_id}/config")
async def update_character_config(
    request: Request,
    character_id: str,
    body: CharacterConfigUpdateIn,
) -> dict[str, Any]:
    loader = request.app.state.loader
    try:
        if body.raw_yaml is not None:
            saved = loader.save_raw_yaml(character_id, body.raw_yaml)
        else:
            current = loader.get(character_id)
            if body.meta is not None:
                current.meta = body.meta
            if body.tts is not None:
                current.tts = body.tts
            if body.corrections is not None:
                current.corrections = [c.strip() for c in body.corrections if c.strip()]
            if body.daily_routine is not None:
                current.persona.daily_routine = body.daily_routine
            if body.relationship is not None:
                current.emotional_dynamics.relationship = body.relationship
            if body.user_nickname is not None:
                current.emotional_dynamics.user_nickname = body.user_nickname
            saved = loader.save_config(character_id, current)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (yaml.YAMLError, ValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"配置格式校验失败：{exc}") from exc

    return {"config": saved.model_dump(), "raw_yaml": loader.read_raw_yaml(character_id)}


@router.get("/audio/{filename}")
async def get_audio(request: Request, filename: str) -> FileResponse:
    safe_name = Path(filename).name
    audio_path: Path = request.app.state.settings.audio_dir / safe_name
    if not audio_path.exists() or not audio_path.is_file():
        raise HTTPException(status_code=404, detail="Audio file not found")
    return FileResponse(audio_path)
