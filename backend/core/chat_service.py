import asyncio
import logging
import uuid
from typing import Awaitable, Callable
from backend.adapters.llm import LLMAdapter
from backend.adapters.tts_gptsovits import GPTSoVITSAdapter, clean_text_for_tts
from backend.adapters.weather import WeatherAdapter
from backend.core.character_loader import CharacterLoader
from backend.core.memory_manager import MemoryManager
from backend.core.prompt_builder import (
    build_chat_messages,
    get_now,
    split_emotion_bubbles,
)
from backend.core.runtime_config import UserSchedule, format_user_schedule_context
from backend.db.repository import Repository
from backend.schemas.character import CharacterConfig
from backend.schemas.models import MessageOut

logger = logging.getLogger(__name__)

BroadcastFn = Callable[[dict], Awaitable[None]]


class ChatService:
    def __init__(
        self,
        repo: Repository,
        loader: CharacterLoader,
        llm: LLMAdapter,
        tts: GPTSoVITSAdapter,
        weather: WeatherAdapter,
        broadcast: BroadcastFn,
        tts_global_enabled: bool = True,
        get_user_schedule: Callable[[], UserSchedule] | None = None,
        memory_manager: MemoryManager | None = None,
    ):
        self.repo = repo
        self.loader = loader
        self.llm = llm
        self.tts = tts
        self.weather = weather
        self.broadcast = broadcast
        self.tts_global_enabled = tts_global_enabled
        self.get_user_schedule = get_user_schedule
        self.memory_manager = memory_manager or MemoryManager(repo)

    async def is_tts_enabled(self) -> bool:
        val = await self.repo.get_state("tts_enabled")
        if val is not None:
            return val.lower() == "true"
        return self.tts_global_enabled

    async def handle_user_message(
        self,
        character_id: str,
        content: str,
        bubble_delay_seconds: float = 0.6,
    ) -> list[MessageOut]:
        text = content.strip()
        if not text:
            return []

        char = self.loader.get(character_id)
        now = get_now(char.meta.timezone)
        last_msg = await self.repo.get_last_message(character_id)
        last_msg_at = last_msg.created_at if last_msg else None

        # 1. 保存并广播用户消息
        user_msg = await self.repo.add_message(
            character_id=character_id,
            role="user",
            content=text,
            group_id=uuid.uuid4().hex[:12],
            created_at=now.isoformat(),
            source="chat",
            audio_status="none",
        )
        await self.broadcast({"type": "message", "data": user_msg.model_dump()})
        await self.broadcast({"type": "typing", "data": {"character_id": character_id, "typing": True}})

        try:
            # 2. 收集实时上下文（天气、今日生活日志、分主体长期记忆、最近对话、近期 B 站见闻）
            weather_str, today_logs, grouped_memories, recent, recent_surf = await asyncio.gather(
                self.weather.get_summary(char.meta.location),
                self.repo.list_life_logs(character_id, now.strftime("%Y-%m-%d")),
                self.memory_manager.recall_grouped(character_id, text, include_profile=True),
                self.repo.list_messages(character_id, limit=24),
                self.repo.list_recent_surf_items(character_id, hours=48, limit=5),
            )
            # recent 包含刚刚插入的 user_msg，去掉最后一条避免重复
            history_before_current = [m for m in recent if m.id != user_msg.id]

            user_sched_ctx = (
                format_user_schedule_context(self.get_user_schedule(), now)
                if self.get_user_schedule
                else ""
            )

            prompt_messages = build_chat_messages(
                char=char,
                now=now,
                weather=weather_str,
                last_msg_at=last_msg_at,
                today_logs=today_logs,
                memories=[],
                recent_messages=history_before_current,
                user_input=text,
                user_schedule_context=user_sched_ctx,
                recent_surf=recent_surf,
                grouped_memories=grouped_memories,
            )

            # 3. 调用 LLM 流式生成口语回复，每产出一个完整气泡立刻落库、推送并触发流式 TTS
            allowed_emos = set(char.tts.emotions.keys()) if char.tts.emotions else None
            group_id = uuid.uuid4().hex[:12]
            tts_on = await self.is_tts_enabled()
            should_tts = tts_on and char.tts.is_configured()
            use_stream_tts = should_tts and char.tts.mode == "alltalk"

            replies: list[MessageOut] = []
            last_emotion = ""

            async def _emit_bubble(emotion: str, bubble_text: str) -> None:
                nonlocal last_emotion
                if emotion:
                    last_emotion = emotion
                effective_emo = emotion or last_emotion
                has_speakable = bool(clean_text_for_tts(bubble_text)) if should_tts else False

                if use_stream_tts and has_speakable:
                    msg = await self.repo.add_message(
                        character_id=character_id,
                        role="assistant",
                        content=bubble_text,
                        group_id=group_id,
                        created_at=get_now(char.meta.timezone).isoformat(),
                        source="chat",
                        emotion=effective_emo,
                        audio_status="ready",
                    )
                    updated = await self.repo.update_message_audio(msg.id, "ready", f"stream/{msg.id}")
                    if updated:
                        msg = updated
                    replies.append(msg)
                    await self.broadcast({"type": "message", "data": msg.model_dump()})
                    # 第 2、3 条气泡提前后台预热缓存，利用第 1 条播放期间完成合成，实现句间 0 秒衔接
                    if len(replies) >= 2:
                        asyncio.create_task(self._prewarm_stream_audio(msg.id, bubble_text, char, effective_emo))
                else:
                    msg = await self.repo.add_message(
                        character_id=character_id,
                        role="assistant",
                        content=bubble_text,
                        group_id=group_id,
                        created_at=get_now(char.meta.timezone).isoformat(),
                        source="chat",
                        emotion=effective_emo,
                        audio_status="pending" if (should_tts and has_speakable) else "none",
                    )
                    replies.append(msg)
                    await self.broadcast({"type": "message", "data": msg.model_dump()})
                    # 第 2、3 条气泡提前后台预热缓存，利用第 1 条播放期间完成合成，实现句间 0 秒衔接
                    if len(replies) >= 2:
                        asyncio.create_task(self._prewarm_stream_audio(msg.id, bubble_text, char, effective_emo))
                    if should_tts and has_speakable:
                        asyncio.create_task(self._synthesize_audio(msg.id, bubble_text, char, effective_emo))

            max_bubbles = 3
            if hasattr(self.llm, "chat_stream"):
                buf = ""
                async for delta in self.llm.chat_stream(prompt_messages):
                    buf += delta
                    while "||" in buf and len(replies) < max_bubbles - 1:
                        part, buf = buf.split("||", 1)
                        parsed = split_emotion_bubbles(part, allowed_emotions=allowed_emos, max_bubbles=1)
                        for emo, btext in parsed:
                            if btext:
                                await _emit_bubble(emo, btext)
                if buf.strip():
                    remaining_slots = max(1, max_bubbles - len(replies))
                    parsed_tail = split_emotion_bubbles(
                        buf,
                        allowed_emotions=allowed_emos,
                        max_bubbles=remaining_slots,
                    )
                    for idx, (emo, btext) in enumerate(parsed_tail):
                        if idx > 0 and bubble_delay_seconds > 0 and not use_stream_tts:
                            await asyncio.sleep(bubble_delay_seconds)
                        if btext:
                            await _emit_bubble(emo, btext)
            else:
                raw_reply = await self.llm.chat(prompt_messages)
                bubbles = split_emotion_bubbles(raw_reply, allowed_emotions=allowed_emos, max_bubbles=max_bubbles)
                for idx, (emo, btext) in enumerate(bubbles):
                    if idx > 0 and bubble_delay_seconds > 0:
                        await asyncio.sleep(bubble_delay_seconds)
                    await _emit_bubble(emo, btext)

            return replies
        finally:
            await self.broadcast({"type": "typing", "data": {"character_id": character_id, "typing": False}})

    async def retry_tts(self, message_id: int) -> MessageOut | None:
        msg = await self.repo.get_message(message_id)
        if not msg or msg.role != "assistant":
            return None
        char = self.loader.get(msg.character_id)
        updated = await self.repo.update_message_audio(msg.id, "pending")
        if updated:
            await self.broadcast({"type": "audio_pending", "data": updated.model_dump()})
        asyncio.create_task(self._synthesize_audio(msg.id, msg.content, char, msg.emotion))
        return updated

    async def _prewarm_stream_audio(
        self,
        message_id: int,
        text: str,
        char: CharacterConfig,
        emotion: str = "",
    ) -> None:
        try:
            # 稍微让出 0.15s，确保第 1 条气泡的前端流式请求先拿到 TTS 锁
            await asyncio.sleep(0.15)
            got_any = False
            async for _ in self.tts.stream_and_cache(message_id, text, char.tts, emotion=emotion):
                got_any = True
            if got_any:
                cached = self.tts.get_cached_path(message_id, "mp3")
                if cached.exists():
                    await self.repo.update_message_audio(message_id, "ready", cached.name)
        except Exception as exc:
            logger.debug("Stream audio prewarm skipped/failed for msg %s: %s", message_id, exc)

    async def _synthesize_audio(
        self,
        message_id: int,
        text: str,
        char: CharacterConfig,
        emotion: str = "",
    ) -> None:
        try:
            filename = await self.tts.synthesize(message_id, text, char.tts, emotion=emotion)
            if filename:
                updated = await self.repo.update_message_audio(message_id, "ready", filename)
                if updated:
                    await self.broadcast({"type": "audio_ready", "data": updated.model_dump()})
            else:
                updated = await self.repo.update_message_audio(message_id, "none")
                if updated:
                    await self.broadcast({"type": "audio_ready", "data": updated.model_dump()})
        except Exception as exc:
            logger.warning("TTS synthesis failed for msg %s: %s", message_id, exc)
            updated = await self.repo.update_message_audio(message_id, "failed")
            if updated:
                await self.broadcast({"type": "audio_failed", "data": updated.model_dump()})
