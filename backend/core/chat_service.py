import asyncio
import logging
import uuid
from typing import Awaitable, Callable
from backend.adapters.llm import LLMAdapter
from backend.adapters.tts_gptsovits import GPTSoVITSAdapter
from backend.adapters.weather import WeatherAdapter
from backend.core.character_loader import CharacterLoader
from backend.core.prompt_builder import build_chat_messages, get_now, split_emotion_bubbles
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
    ):
        self.repo = repo
        self.loader = loader
        self.llm = llm
        self.tts = tts
        self.weather = weather
        self.broadcast = broadcast
        self.tts_global_enabled = tts_global_enabled
        self.get_user_schedule = get_user_schedule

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
            # 2. 收集实时上下文（天气、今日生活日志、相关记忆、最近对话）
            weather_str, today_logs, memories, recent = await asyncio.gather(
                self.weather.get_summary(char.meta.location),
                self.repo.list_life_logs(character_id, now.strftime("%Y-%m-%d")),
                self.repo.search_memories(character_id, text, limit=4),
                self.repo.list_messages(character_id, limit=24),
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
                memories=memories,
                recent_messages=history_before_current,
                user_input=text,
                user_schedule_context=user_sched_ctx,
            )

            # 3. 调用 LLM 生成口语回复，并解析每条气泡的情绪标签
            raw_reply = await self.llm.chat(prompt_messages)
            allowed_emos = set(char.tts.emotions.keys()) if char.tts.emotions else None
            bubbles = split_emotion_bubbles(raw_reply, allowed_emotions=allowed_emos, max_bubbles=3)

            # 4. 逐条落库、推送文本气泡，并异步触发 TTS
            group_id = uuid.uuid4().hex[:12]
            tts_on = await self.is_tts_enabled()
            should_tts = tts_on and char.tts.is_configured()

            replies: list[MessageOut] = []
            for idx, (emotion, bubble) in enumerate(bubbles):
                if idx > 0 and bubble_delay_seconds > 0:
                    await asyncio.sleep(bubble_delay_seconds)
                msg = await self.repo.add_message(
                    character_id=character_id,
                    role="assistant",
                    content=bubble,
                    group_id=group_id,
                    created_at=get_now(char.meta.timezone).isoformat(),
                    source="chat",
                    emotion=emotion,
                    audio_status="pending" if should_tts else "none",
                )
                replies.append(msg)
                await self.broadcast({"type": "message", "data": msg.model_dump()})

                if should_tts:
                    asyncio.create_task(self._synthesize_audio(msg.id, bubble, char, emotion))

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
