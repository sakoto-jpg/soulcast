from pathlib import Path
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from backend.core.prompt_builder import get_now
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


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/characters", response_model=list[CharacterSummaryOut])
async def list_characters(request: Request) -> list[CharacterSummaryOut]:
    loader = request.app.state.loader
    items: list[CharacterSummaryOut] = []
    for cid in loader.list_ids():
        try:
            char = loader.get(cid)
            items.append(
                CharacterSummaryOut(
                    id=char.meta.id,
                    name=char.meta.name,
                    avatar=char.meta.avatar,
                    tts_configured=char.tts.is_configured(),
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
    await request.app.state.ws_manager.broadcast({"type": "tts_toggled", "data": {"enabled": body.enabled}})
    return {"enabled": body.enabled}


@router.get("/audio/{filename}")
async def get_audio(request: Request, filename: str) -> FileResponse:
    safe_name = Path(filename).name
    audio_path: Path = request.app.state.settings.audio_dir / safe_name
    if not audio_path.exists() or not audio_path.is_file():
        raise HTTPException(status_code=404, detail="Audio file not found")
    return FileResponse(audio_path)
