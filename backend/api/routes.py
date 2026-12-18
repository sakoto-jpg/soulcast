from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
from typing import Any, Literal
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError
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
    MemoryCandidate,
    MemoryOut,
    MemoryScope,
    MemorySourceOut,
    MemoryType,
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


class CreateMemoryIn(BaseModel):
    character_id: str | None = None
    scope: MemoryScope = "user"
    mem_type: MemoryType = "fact"
    content: str
    importance: float = Field(default=0.75, ge=0.0, le=1.0)
    event_at: str = ""


class UpdateMemoryIn(BaseModel):
    character_id: str | None = None
    content: str | None = None
    scope: MemoryScope | None = None
    mem_type: MemoryType | None = None
    importance: float | None = Field(default=None, ge=0.0, le=1.0)
    event_at: str | None = None
    valid_to: str | None = None
    status: Literal["active", "archived"] | None = None
    as_supersede: bool = False


class ResolveMemoryIn(BaseModel):
    character_id: str | None = None
    resolution: Literal["keep_this", "keep_both"]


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
    q: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
) -> list[MemoryOut]:
    cid = character_id or request.app.state.settings.default_character_id
    return await request.app.state.repo.list_memories(cid, limit=limit, scope=scope, status=status, query=q)


@router.post("/memories", response_model=MemoryOut)
async def create_memory(request: Request, body: CreateMemoryIn) -> MemoryOut:
    cid = body.character_id or request.app.state.settings.default_character_id
    content = body.content.strip()
    if len(content) < 2:
        raise HTTPException(status_code=400, detail="记忆内容过短")
    ts = datetime.now(timezone.utc).isoformat()
    # 对相同主体+规范化文本生成稳定 source_ref，避免重复点击保存被当成多份独立证据虚增置信度
    norm_key = re.sub(r"[\s，。！？!?,.;；：:\"'“”‘’]+", "", content).lower()
    stable_hash = hashlib.sha1(f"{body.scope}:{norm_key}".encode("utf-8")).hexdigest()[:12]
    attribution = {
        "self": "character_self",
        "user": "user",
        "shared": "user",
        "external_perception": "audience",
    }.get(body.scope, "user")
    cand = MemoryCandidate(
        scope=body.scope,
        mem_type=body.mem_type,
        content=content,
        event_at=body.event_at.strip(),
        observed_at=ts,
        source_type="manual",
        source_ref=f"manual:{body.scope}:{stable_hash}",
        attribution=attribution,
        evidence_level="direct_statement",
        confidence=0.95,
        importance=body.importance,
    )
    mm = request.app.state.memory_manager
    report = await mm.ingest_candidates_with_report(cid, [cand], now_iso=ts)
    if report.saved:
        return report.saved[0]
    if report.merged_memories:
        return report.merged_memories[0]
    raise HTTPException(status_code=400, detail="记忆未能写入，请检查内容是否有效")


@router.patch("/memories/{memory_id}", response_model=MemoryOut)
async def update_memory(
    request: Request,
    memory_id: int,
    body: UpdateMemoryIn,
) -> MemoryOut:
    cid = body.character_id or request.app.state.settings.default_character_id
    repo = request.app.state.repo
    existing = await repo.get_memory(cid, memory_id)
    if existing is None or existing.status == "deleted":
        raise HTTPException(status_code=404, detail="Memory not found")

    if existing.status not in ("active", "archived"):
        raise HTTPException(
            status_code=400,
            detail=f"当前状态（{existing.status}）不允许直接编辑或恢复，请使用冲突裁决或查看历史版本",
        )

    ts = datetime.now(timezone.utc).isoformat()
    if body.as_supersede:
        new_content = (body.content if body.content is not None else existing.content).strip()
        if len(new_content) < 2:
            raise HTTPException(status_code=400, detail="修正后的记忆内容过短")
        if existing.status != "active":
            raise HTTPException(status_code=400, detail="仅支持对生效中（active）的记忆创建修正版本")
        new_scope = body.scope or existing.scope
        cand = MemoryCandidate(
            scope=new_scope,
            mem_type=body.mem_type or existing.mem_type,
            content=new_content,
            event_at=body.event_at.strip() if body.event_at is not None else existing.event_at,
            valid_from=ts,
            observed_at=ts,
            source_type="manual",
            source_ref=f"manual:edit:{memory_id}:{ts}",
            attribution=existing.attribution if new_scope == existing.scope else (
                "character_self" if new_scope == "self" else "user"
            ),
            evidence_level="direct_statement",
            confidence=0.95,
            importance=body.importance if body.importance is not None else existing.importance,
        )
        try:
            updated = await request.app.state.memory_manager.supersede(cid, memory_id, cand, now_iso=ts)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=400, detail="修正版本创建失败")
        return updated

    if body.content is not None and len(body.content.strip()) < 2:
        raise HTTPException(status_code=400, detail="记忆内容过短")
    try:
        updated = await repo.update_memory(
            cid,
            memory_id,
            content=body.content,
            scope=body.scope,
            mem_type=body.mem_type,
            importance=body.importance,
            event_at=body.event_at,
            valid_to=body.valid_to,
            status=body.status,
            updated_at=ts,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return updated


@router.post("/memories/{memory_id}/resolve", response_model=MemoryOut)
async def resolve_memory(
    request: Request,
    memory_id: int,
    body: ResolveMemoryIn,
) -> MemoryOut:
    cid = body.character_id or request.app.state.settings.default_character_id
    ts = datetime.now(timezone.utc).isoformat()
    try:
        resolved = await request.app.state.repo.resolve_disputed_memory_atomic(
            cid, memory_id, body.resolution, updated_at=ts
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if resolved is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return resolved


@router.delete("/memories/{memory_id}")
async def delete_memory(
    request: Request,
    memory_id: int,
    character_id: str | None = None,
    hard: bool = False,
) -> dict[str, Any]:
    cid = character_id or request.app.state.settings.default_character_id
    ts = datetime.now(timezone.utc).isoformat()
    ok = await request.app.state.repo.delete_memory(cid, memory_id, hard=hard, updated_at=ts)
    if not ok:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"deleted": True, "hard": hard, "id": memory_id}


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
