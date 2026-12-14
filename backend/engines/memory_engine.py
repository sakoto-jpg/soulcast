import logging
from backend.adapters.llm import LLMAdapter
from backend.core.character_loader import CharacterLoader
from backend.core.prompt_builder import get_now
from backend.db.repository import Repository
from backend.schemas.models import MemoryOut

logger = logging.getLogger(__name__)


class MemoryEngine:
    """每日对话摘要引擎：提炼关键事实与互动梗存入 memories 表。"""

    def __init__(self, repo: Repository, loader: CharacterLoader, llm: LLMAdapter):
        self.repo = repo
        self.loader = loader
        self.llm = llm

    async def summarize_day(self, character_id: str, date_str: str | None = None) -> MemoryOut | None:
        char = self.loader.get(character_id)
        now = get_now(char.meta.timezone)
        target_date = date_str or now.strftime("%Y-%m-%d")

        msgs = await self.repo.list_messages_by_date(character_id, target_date)
        if len(msgs) < 4:
            logger.info("Skip daily summary for %s on %s (too few messages: %d)", character_id, target_date, len(msgs))
            return None

        transcript = "\n".join(
            f"{'对方' if m.role == 'user' else char.meta.name}: {m.content}"
            for m in msgs[-80:]
        )
        prompt = f"""请把下面 {target_date} 的聊天记录提炼成一段 40～100 字的长期记忆摘要，重点保留：
1. 对方提到的重要近况、喜好、约定或情绪；
2. 你们之间新产生的梗或值得记住的小事。
不要写废话，直接输出纯文本摘要。

聊天记录：
{transcript}"""

        summary = await self.llm.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            max_tokens=200,
        )
        if not summary:
            return None

        return await self.repo.add_memory(
            character_id=character_id,
            mem_type="daily_summary",
            content=summary.strip(),
            created_at=now.isoformat(),
        )
