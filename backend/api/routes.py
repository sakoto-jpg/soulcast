from pathlib import Path
from typing import Any
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ValidationError
import yaml
from backend.adapters.bilibili import BilibiliAdapter
from backend.core.prompt_builder import get_now
from backend.core.runtime_config import (
    GlobalSettingsOut,
    GlobalSettingsUpdate,
    save_global_settings,
)
from backend.schemas.character import CharacterMeta, SurfingInterests, TTSConfig
from backend.schemas.models import (
    CharacterStatusOut,
    CharacterSummaryOut,
    LifeLogOut,
    MemoryOut,
    MemorySourceOut,
    MessageOut,
    SurfItemOut,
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


class TriggerSurfIn(BaseModel):
    character_id: str | None = None
    allow_proactive: bool = True
    force_share: bool = False


class BilibiliTestIn(BaseModel):
    cookie: str | None = None


class CharacterConfigUpdateIn(BaseModel):
    raw_yaml: str | None = None
    meta: CharacterMeta | None = None
    tts: TTSConfig | None = None
    surfing_interests: SurfingInterests | None = None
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
    scope: str | None = None,
    status: str | None = "active",
    limit: int = Query(default=20, ge=1, le=100),
) -> list[MemoryOut]:
    cid = character_id or request.app.state.settings.default_character_id
    return await request.app.state.repo.list_memories(cid, limit=limit, scope=scope, status=status)


@router.get("/memories/{memory_id}/sources", response_model=list[MemorySourceOut])
async def list_memory_sources(
    request: Request,
    memory_id: int,
    character_id: str | None = None,
) -> list[MemorySourceOut]:
    cid = character_id or request.app.state.settings.default_character_id
    return await request.app.state.repo.list_memory_sources(cid, memory_id)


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


@router.get("/surf-items", response_model=list[SurfItemOut])
async def list_surf_items(
    request: Request,
    character_id: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
) -> list[SurfItemOut]:
    cid = character_id or request.app.state.settings.default_character_id
    return await request.app.state.repo.list_surf_items(cid, limit=limit)


@router.post("/surf-items/trigger", response_model=list[SurfItemOut])
async def trigger_surf(request: Request, body: TriggerSurfIn) -> list[SurfItemOut]:
    cid = body.character_id or request.app.state.settings.default_character_id
    try:
        return await request.app.state.surf_engine.tick(
            cid,
            allow_proactive=body.allow_proactive,
            force_share=body.force_share,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/settings/bilibili-test")
async def test_bilibili_cookie(request: Request, body: BilibiliTestIn) -> dict[str, Any]:
    if body.cookie and body.cookie.strip():
        temp = BilibiliAdapter(cookie=body.cookie)
        return await temp.test_connection()
    return await request.app.state.bilibili.test_connection()


@router.get("/settings/global", response_model=GlobalSettingsOut)
async def get_global_settings(request: Request) -> GlobalSettingsOut:
    g = request.app.state.global_settings
    ls = request.app.state.life_scheduler
    ss = request.app.state.surf_scheduler
    next_life = ls.get_next_runs() if ls is not None else {}
    next_surf = ss.get_next_runs() if ss is not None else {}
    return GlobalSettingsOut.from_settings(g, next_life_runs=next_life, next_surf_runs=next_surf)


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
    ss = request.app.state.surf_scheduler
    next_life = ls.get_next_runs() if ls is not None else {}
    next_surf = ss.get_next_runs() if ss is not None else {}
    return GlobalSettingsOut.from_settings(saved, next_life_runs=next_life, next_surf_runs=next_surf)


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
            if body.surfing_interests is not None:
                current.surfing_interests = body.surfing_interests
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


@router.get("/audio/stream/{message_id}")
async def stream_audio(request: Request, message_id: int):
    repo = request.app.state.repo
    loader = request.app.state.loader
    tts = request.app.state.tts

    msg = await repo.get_message(message_id)
    if not msg or msg.role != "assistant":
        raise HTTPException(status_code=404, detail="Message not found")

    cached_path: Path = tts.get_cached_path(message_id, "mp3")
    if cached_path.exists() and cached_path.stat().st_size > 0:
        return FileResponse(cached_path, media_type="audio/mpeg")

    char = loader.get(msg.character_id)
    if not char.tts.is_configured():
        raise HTTPException(status_code=400, detail="TTS not configured for this character")

    if char.tts.mode != "alltalk":
        filename = await tts.synthesize(msg.id, msg.content, char.tts, emotion=msg.emotion)
        if not filename:
            raise HTTPException(status_code=404, detail="Empty audio")
        await repo.update_message_audio(msg.id, "ready", filename)
        return FileResponse(request.app.state.settings.audio_dir / filename)

    async def _gen():
        got_any = False
        try:
            async for chunk in tts.stream_and_cache(msg.id, msg.content, char.tts, emotion=msg.emotion):
                got_any = True
                yield chunk
            if got_any and cached_path.exists():
                await repo.update_message_audio(msg.id, "ready", cached_path.name)
        except Exception:
            await repo.update_message_audio(msg.id, "failed")
            raise

    return StreamingResponse(
        _gen(),
        media_type="audio/mpeg",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/audio/{filename}")
async def get_audio(request: Request, filename: str) -> FileResponse:
    safe_name = Path(filename).name
    audio_path: Path = request.app.state.settings.audio_dir / safe_name
    if not audio_path.exists() or not audio_path.is_file():
        raise HTTPException(status_code=404, detail="Audio file not found")
    return FileResponse(audio_path)
