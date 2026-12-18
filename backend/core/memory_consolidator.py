from dataclasses import dataclass
import logging
from typing import Literal
from backend.adapters.llm import LLMAdapter
from backend.schemas.models import MemoryCandidate, MemoryOut

logger = logging.getLogger(__name__)

ConsolidationAction = Literal["distinct", "corroborate", "conflict", "supersede"]


@dataclass
class ConsolidationDecision:
    action: ConsolidationAction = "distinct"
    target_id: int | None = None
    reason: str = ""


class MemoryConsolidator:
    """保守型只读记忆关系判定器：仅判断 distinct / corroborate / conflict / supersede，绝不改写旧记忆正文。"""

    def __init__(self, llm: LLMAdapter | None = None):
        self.llm = llm

    async def evaluate(
        self,
        candidate: MemoryCandidate,
        existing: list[MemoryOut],
    ) -> ConsolidationDecision:
        if not self.llm or not existing:
            return ConsolidationDecision(action="distinct")

        existing_lines = "\n".join(
            f"- ID={m.id} | type={m.mem_type} | evidence={m.evidence_level} | content={m.content}"
            for m in existing[:3]
        )
        valid_ids = {m.id for m in existing[:3]}

        prompt = f"""请判断一条新记忆候选与同主体已有记忆之间的关系（宁漏勿错，拿不准一律选 distinct）。

# 新记忆候选
- scope={candidate.scope} | type={candidate.mem_type} | evidence={candidate.evidence_level}
- content={candidate.content}

# 已有记忆列表
{existing_lines}

# 可选关系（四选一）
1. corroborate：新候选与某条已有记忆表达的是【同一事实或同一稳定偏好】，属于再次印证（不是不同话题）。
2. conflict：新候选与某条已有记忆【直接矛盾】，且没有明确说“以前怎样、现在改变了”。
3. supersede：新候选明确表达【状态/偏好发生了时间演变或更新】（如“以前喜欢但现在不玩了/改用XX了”），足以替代某条旧记忆。
4. distinct：两者描述的是不同事件、不同细节，或无法确定关系（默认选项）。

严格输出 JSON：
{{"action": "distinct | corroborate | conflict | supersede", "target_id": null, "reason": "不超过30字简短理由"}}"""

        try:
            data = await self.llm.chat_json(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=160,
            )
            action = str(data.get("action") or "distinct").strip().lower()
            raw_tid = data.get("target_id")
            tid = int(raw_tid) if raw_tid is not None and str(raw_tid).isdigit() else None
            reason = str(data.get("reason") or "").strip()[:120]

            if action not in ("distinct", "corroborate", "conflict", "supersede"):
                return ConsolidationDecision(action="distinct")
            if action != "distinct" and tid not in valid_ids:
                return ConsolidationDecision(action="distinct")
            return ConsolidationDecision(
                action=action,  # type: ignore[arg-type]
                target_id=tid,
                reason=reason,
            )
        except Exception as exc:
            logger.warning("MemoryConsolidator evaluate failed (falling back to distinct): %s", exc)
            return ConsolidationDecision(action="distinct")
