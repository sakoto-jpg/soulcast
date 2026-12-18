import asyncio
import logging
import uuid
from datetime import datetime
from typing import Awaitable, Callable
from backend.adapters.notify import NotifyAdapter
from backend.adapters.tts_gptsovits import GPTSoVITSAdapter
from backend.core.character_loader import CharacterLoader
from backend.core.prompt_builder import get_now, split_emotion_bubbles
from backend.db.repository import Repository
from backend.schemas.models import LinkCardOut, MessageOut

logger = logging.getLogger(__name__)

BroadcastFn = Callable[[dict], Awaitable[None]]
HasClientsFn = Callable[[], bool]


class ProactiveService:
    """统一的主动消息发送通道（供 LifeEngine 与未来 Phase 1.5 SurfEngine 共用）。"""

    def __init__(
        self,
        repo: Repository,
        loader: CharacterLoader,
        tts: GPTSoVITSAdapter,
        notifier: NotifyAdapter,
        broadcast: BroadcastFn,
        has_active_clients: HasClientsFn,
        tts_global_enabled: bool = True,
        quiet_hours_start: int = 1,
        quiet_hours_end: int = 8,
        cooldown_minutes: int = 240,
        recent_chat_cooldown_minutes: int = 60,
    ):
        self.repo = repo
        self.loader = loader
        self.tts = tts
        self.notifier = notifier
        self.broadcast = broadcast
        self.has_active_clients = has_active_clients
        self.tts_global_enabled = tts_global_enabled
        self.quiet_hours_start = quiet_hours_start
        self.quiet_hours_end = quiet_hours_end
        self.cooldown_minutes = cooldown_minutes
        self.recent_chat_cooldown_minutes = recent_chat_cooldown_minutes

    def _in_quiet_hours(self, hour: int) -> bool:
        if self.quiet_hours_start < self.quiet_hours_end:
            return self.quiet_hours_start <= hour < self.quiet_hours_end
        return hour >= self.quiet_hours_start or hour < self.quiet_hours_end

    async def can_send_proactive(self, character_id: str, now: datetime) -> bool:
        if self._in_quiet_hours(now.hour):
            return False

        last_iso = await self.repo.get_state(f"last_proactive_at:{character_id}")
        if last_iso:
            try:
                last_dt = datetime.fromisoformat(last_iso)
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=now.tzinfo)
                elapsed_min = (now - last_dt).total_seconds() / 60.0
                if elapsed_min < self.cooldown_minutes:
                    return False
            except Exception:
                pass

        # 最近对话冷却：如果刚和该角色聊过天不久，不打断/不重复主动搭话
        if self.recent_chat_cooldown_minutes > 0:
            last_msg = await self.repo.get_last_message(character_id)
            if last_msg and last_msg.created_at:
                try:
                    msg_dt = datetime.fromisoformat(last_msg.created_at)
                    if msg_dt.tzinfo is None:
                        msg_dt = msg_dt.replace(tzinfo=now.tzinfo)
                    since_chat_min = (now - msg_dt).total_seconds() / 60.0
                    if since_chat_min < self.recent_chat_cooldown_minutes:
                        return False
                except Exception:
                    pass

        return True

    async def send_proactive(
        self,
        character_id: str,
        raw_text: str,
        source: str = "proactive_life",
        force: bool = False,
        link_card: LinkCardOut | None = None,
    ) -> list[MessageOut]:
        char = self.loader.get(character_id)
        now = get_now(char.meta.timezone)

        if not force and not await self.can_send_proactive(character_id, now):
            logger.info("Proactive message skipped due to quiet hours or cooldown.")
            return []

        allowed_emos = set(char.tts.emotions.keys()) if char.tts.emotions else None
        bubbles = split_emotion_bubbles(raw_text, allowed_emotions=allowed_emos, max_bubbles=3)
        group_id = uuid.uuid4().hex[:12]
        tts_state = await self.repo.get_state("tts_enabled")
        tts_on = (tts_state != "false") if tts_state is not None else self.tts_global_enabled
        should_tts = tts_on and char.tts.is_configured()

        created: list[MessageOut] = []
        plain_texts: list[str] = []
        for idx, (emotion, bubble) in enumerate(bubbles):
            plain_texts.append(bubble)
            card_for_msg = link_card if idx == len(bubbles) - 1 else None
            msg = await self.repo.add_message(
                character_id=character_id,
                role="assistant",
                content=bubble,
                group_id=group_id,
                created_at=get_now(char.meta.timezone).isoformat(),
                source=source,
                emotion=emotion,
                audio_status="pending" if should_tts else "none",
                link_card=card_for_msg,
            )
            created.append(msg)
            await self.broadcast({"type": "message", "data": msg.model_dump()})
            if should_tts:
                asyncio.create_task(self._synthesize_and_notify(msg.id, bubble, char, emotion))
            if idx < len(bubbles) - 1:
                await asyncio.sleep(0.5)

        await self.repo.set_state(f"last_proactive_at:{character_id}", now.isoformat())

        # 当网页端无活跃连接（或始终需要提醒）时，通过企业微信推送
        if not self.has_active_clients() or force:
            joined = "\n".join(plain_texts)
            if link_card is not None:
                joined += f"\n\n[{link_card.tag}] {link_card.title}\n{link_card.url}"
            await self.notifier.send(char.meta.name, joined)

        return created

    async def _synthesize_and_notify(self, message_id: int, text: str, char, emotion: str = "") -> None:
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
            logger.warning("Proactive TTS failed for msg %s: %s", message_id, exc)
            updated = await self.repo.update_message_audio(message_id, "failed")
            if updated:
                await self.broadcast({"type": "audio_failed", "data": updated.model_dump()})
