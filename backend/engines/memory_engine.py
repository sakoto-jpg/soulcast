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

        prompt = f"""请从下面 {target_date} 的聊天记录中，提炼有长期价值的记忆候选（过滤一次性无意义寒暄）。
严格输出 JSON 对象：
{{
  "memories": [
    {{
      "scope": "user | self | shared",
      "mem_type": "fact | preference | episode | relationship",
      "content": "20到70字清晰简洁的长期记忆事实",
      "attribution": "user | character_self | unknown",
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
                content = str(item.get("content") or "").strip()
                if not content:
                    continue
                scope = str(item.get("scope") or "unknown").strip()
                if scope not in ("self", "user", "shared"):
                    scope = "unknown"
                candidates.append(
                    MemoryCandidate(
                        scope=scope,  # type: ignore[arg-type]
                        mem_type=str(item.get("mem_type") or "fact").strip(),  # type: ignore[arg-type]
                        content=content,
                        event_at=target_date,
                        observed_at=now.isoformat(),
                        source_type="chat",
                        source_ref=f"msg:{last_msg_id}",
                        attribution=str(item.get("attribution") or ("user" if scope == "user" else "unknown")).strip(),
                        evidence_level="direct_statement",
                        confidence=0.85,
                        importance=float(item.get("importance") or 0.65),
                        metadata={"date": target_date, "message_count": len(recent_msgs)},
                    )
                )
            if not candidates:
                fb = str(data.get("fallback_summary") or "").strip()
                if fb:
                    candidates.append(
                        MemoryCandidate(
                            scope="unknown",
                            mem_type="daily_summary",
                            content=fb,
                            event_at=target_date,
                            observed_at=now.isoformat(),
                            source_type="chat",
                            source_ref=f"msg:{last_msg_id}",
                            attribution="unknown",
                            evidence_level="inference",
                            confidence=0.6,
                            importance=0.5,
                            metadata={"date": target_date},
                        )
                    )
        except Exception as exc:
            logger.warning("Structured chat memory extraction failed for %s: %s", character_id, exc)
            return None

        saved = await self.memory_manager.ingest_candidates(character_id, candidates, now_iso=now.isoformat())
        return saved[0] if saved else None
