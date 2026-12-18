import logging
from backend.adapters.llm import LLMAdapter
from backend.core.character_loader import CharacterLoader
from backend.core.memory_manager import MemoryManager
from backend.core.prompt_builder import get_now
from backend.db.repository import Repository
from backend.schemas.models import MemoryCandidate, MemoryOut

logger = logging.getLogger(__name__)


class MemoryEngine:
    """对话记忆提炼引擎：从聊天记录中分类提取 self / user / shared 长期记忆候选。"""

    def __init__(
        self,
        repo: Repository,
        loader: CharacterLoader,
        llm: LLMAdapter,
        memory_manager: MemoryManager | None = None,
    ):
        self.repo = repo
        self.loader = loader
        self.llm = llm
        self.memory_manager = memory_manager or MemoryManager(repo)

    async def summarize_day(self, character_id: str, date_str: str | None = None) -> MemoryOut | None:
        char = self.loader.get(character_id)
        now = get_now(char.meta.timezone)
        target_date = date_str or now.strftime("%Y-%m-%d")

        msgs = await self.repo.list_messages_by_date(character_id, target_date)
        if len(msgs) < 4:
            logger.info("Skip daily summary for %s on %s (too few messages: %d)", character_id, target_date, len(msgs))
            return None

        recent_msgs = msgs[-80:]
        transcript = "\n".join(
            f"[#{m.id}] {'对方' if m.role == 'user' else char.meta.name}: {m.content}"
            for m in recent_msgs
        )
        last_msg_id = recent_msgs[-1].id

        valid_msg_ids = {m.id for m in recent_msgs}
        prompt = f"""请从下面 {target_date} 的聊天记录中，提炼有长期价值的记忆候选（过滤一次性无意义寒暄）。
严格输出 JSON 对象：
{{
  "memories": [
    {{
      "scope": "user | self | shared",
      "mem_type": "fact | preference | episode | relationship",
      "content": "20到70字清晰简洁的长期记忆事实",
      "attribution": "user | character_self | unknown",
      "event_at": "仅当对话明确说出具体事件发生日期时填 YYYY-MM-DD，否则留空字符串（绝不要把聊天当天日期误填为事件日期）",
      "source_msg_ids": [12, 13],
      "importance": 0.7
    }}
  ],
  "fallback_summary": "如果上面没有独立条目，用40到80字概括今天最值得记住的事；否则留空"
}}
分类规则：
- user：对方明确表达的长期偏好、近况、计划、个人资料；
- shared：双方共同约定、共同经历或新产生的专属梗；
- self：角色明确确认过的自身经历或表态（普通闲聊吐槽不要硬塞进 self）。

聊天记录：
{transcript}"""

        candidates: list[MemoryCandidate] = []
        try:
            data = await self.llm.chat_json(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.35,
                max_tokens=450,
            )
            raw_list = data.get("memories") if isinstance(data.get("memories"), list) else []
            for item in raw_list[:5]:
                if not isinstance(item, dict):
                    continue
                raw_ids = item.get("source_msg_ids")
                msg_ids = [
                    int(mid)
                    for mid in (raw_ids if isinstance(raw_ids, list) else [])
                    if str(mid).isdigit() and int(mid) in valid_msg_ids
                ]
                primary_ref = f"msg:{msg_ids[0]}" if msg_ids else f"msg:{last_msg_id}"
                raw_scope = str(item.get("scope") or "unknown").strip().lower()
                safe_scope = raw_scope if raw_scope in ("self", "user", "shared") else "unknown"
                built = MemoryManager.build_candidate_safe(
                    {
                        **item,
                        "scope": safe_scope,
                        "event_at": str(item.get("event_at") or "").strip(),
                    },
                    mem_type="fact",
                    observed_at=now.isoformat(),
                    source_type="chat",
                    source_ref=primary_ref,
                    attribution="user" if safe_scope == "user" else "unknown",
                    evidence_level="direct_statement",
                    confidence=0.85,
                    importance=0.65,
                    metadata={
                        "chat_date": target_date,
                        "source_msg_ids": msg_ids or [last_msg_id],
                    },
                )
                if built is not None:
                    candidates.append(built)
            if not candidates:
                fb = str(data.get("fallback_summary") or "").strip()
                if fb:
                    built_fb = MemoryManager.build_candidate_safe(
                        {"content": fb},
                        scope="unknown",
                        mem_type="daily_summary",
                        event_at="",
                        observed_at=now.isoformat(),
                        source_type="chat",
                        source_ref=f"msg:{last_msg_id}",
                        attribution="unknown",
                        evidence_level="inference",
                        confidence=0.6,
                        importance=0.5,
                        metadata={"chat_date": target_date, "source_msg_ids": [last_msg_id]},
                    )
                    if built_fb is not None:
                        candidates.append(built_fb)
        except Exception as exc:
            logger.warning("Structured chat memory extraction failed for %s: %s", character_id, exc)
            return None

        saved = await self.memory_manager.ingest_candidates(character_id, candidates, now_iso=now.isoformat())
        return saved[0] if saved else None
