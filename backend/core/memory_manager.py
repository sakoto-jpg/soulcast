from datetime import datetime, timezone
import logging
from backend.db.repository import Repository
from backend.schemas.models import MemoryCandidate, MemoryOut

logger = logging.getLogger(__name__)

_EVIDENCE_WEIGHT: dict[str, float] = {
    "direct_statement": 1.0,
    "subtitle": 0.92,
    "official_summary": 0.72,
    "metadata": 0.65,
    "audience_comment": 0.55,
    "inference": 0.45,
}

_VALID_SCOPES = {"self", "user", "shared", "external_perception", "unknown"}
_VALID_TYPES = {"episode", "fact", "preference", "relationship", "observation", "daily_summary"}
_VALID_EVIDENCE = set(_EVIDENCE_WEIGHT.keys())


class MemoryManager:
    """统一记忆审核、写入与分区召回管理器。"""

    def __init__(self, repo: Repository):
        self.repo = repo

    def review_candidate(self, cand: MemoryCandidate) -> MemoryCandidate | None:
        """确定性规则审核：校验来源归属、证据等级、时间语义与模拟内容隔离。"""
        content = (cand.content or "").strip()
        if len(content) < 4:
            return None

        # 规则 1：LifeEngine 模拟生活碎片默认不进入事实记忆
        if cand.source_type == "life_log":
            return None

        scope = cand.scope if cand.scope in _VALID_SCOPES else "unknown"
        mem_type = cand.mem_type if cand.mem_type in _VALID_TYPES else "fact"
        evidence = cand.evidence_level if cand.evidence_level in _VALID_EVIDENCE else "inference"
        attribution = (cand.attribution or "unknown").strip()
        confidence = max(0.05, min(1.0, float(cand.confidence)))
        importance = max(0.05, min(1.0, float(cand.importance)))
        meta = dict(cand.metadata or {})
        account_role = str(meta.get("source_account_role") or "")

        # 规则 2：观众评论严禁归入 self，强制归为 external_perception
        if evidence == "audience_comment" or attribution == "audience":
            scope = "external_perception"
            attribution = "audience"
            if mem_type not in ("observation", "fact"):
                mem_type = "observation"
            confidence = min(confidence, 0.7)

        # 规则 3：其他回放账号（replay_uids）或第三方切片不得凭来源自动归入 self
        if scope == "self":
            if account_role == "replay_account":
                scope = "unknown"
                attribution = "third_party" if attribution == "character_self" else attribution
                confidence = min(confidence, 0.55)
            elif account_role == "third_party" or cand.source_type == "bilibili_clip":
                if attribution != "character_self" or evidence not in ("direct_statement", "subtitle"):
                    scope = "external_perception" if attribution in ("audience", "third_party") else "unknown"
                    confidence = min(confidence, 0.6)

        # 规则 4：二手总结与模型推断限制置信度上限，避免伪装成直接证据
        if evidence == "official_summary":
            confidence = min(confidence, 0.78)
        elif evidence == "inference":
            confidence = min(confidence, 0.65)

        # 规则 5：时间字段不混淆 —— 绝不把外部发布时间 published_at 直接充当 event_at
        event_at = (cand.event_at or "").strip()
        published_at = str(meta.get("published_at") or "").strip()
        if event_at and published_at and event_at == published_at:
            event_at = ""

        return MemoryCandidate(
            scope=scope,  # type: ignore[arg-type]
            mem_type=mem_type,  # type: ignore[arg-type]
            content=content[:300],
            event_at=event_at,
            valid_from=(cand.valid_from or "").strip(),
            valid_to=(cand.valid_to or "").strip(),
            observed_at=(cand.observed_at or "").strip(),
            source_type=(cand.source_type or "legacy").strip(),
            source_ref=(cand.source_ref or "").strip(),
            attribution=attribution,
            evidence_level=evidence,  # type: ignore[arg-type]
            confidence=round(confidence, 3),
            importance=round(importance, 3),
            metadata=meta,
        )

    async def ingest_candidates(
        self,
        character_id: str,
        candidates: list[MemoryCandidate],
        now_iso: str | None = None,
    ) -> list[MemoryOut]:
        """批量审核、去重并正式写入记忆。"""
        ts = now_iso or datetime.now(timezone.utc).isoformat()
        saved: list[MemoryOut] = []
        for raw in candidates:
            reviewed = self.review_candidate(raw)
            if reviewed is None:
                continue
            try:
                dup = await self.repo.find_duplicate_memory(
                    character_id=character_id,
                    scope=reviewed.scope,
                    source_ref=reviewed.source_ref,
                    content=reviewed.content,
                )
                if dup is not None:
                    continue
                mem = await self.repo.add_memory(
                    character_id=character_id,
                    mem_type=reviewed.mem_type,
                    content=reviewed.content,
                    created_at=ts,
                    scope=reviewed.scope,
                    event_at=reviewed.event_at,
                    valid_from=reviewed.valid_from,
                    valid_to=reviewed.valid_to,
                    observed_at=reviewed.observed_at or ts,
                    source_type=reviewed.source_type,
                    source_ref=reviewed.source_ref,
                    attribution=reviewed.attribution,
                    evidence_level=reviewed.evidence_level,
                    confidence=reviewed.confidence,
                    importance=reviewed.importance,
                    status="active",
                    metadata=reviewed.metadata,
                    updated_at=ts,
                )
                saved.append(mem)
            except Exception as exc:
                logger.warning("Failed to ingest memory candidate for %s: %s", character_id, exc)
        return saved

    async def supersede(
        self,
        character_id: str,
        old_memory_id: int,
        new_candidate: MemoryCandidate,
        now_iso: str | None = None,
    ) -> MemoryOut | None:
        """用新证据修正旧记忆：保留旧记录并标记为 superseded，建立 supersedes_id 链。"""
        ts = now_iso or datetime.now(timezone.utc).isoformat()
        reviewed = self.review_candidate(new_candidate)
        if reviewed is None:
            return None
        new_mem = await self.repo.add_memory(
            character_id=character_id,
            mem_type=reviewed.mem_type,
            content=reviewed.content,
            created_at=ts,
            scope=reviewed.scope,
            event_at=reviewed.event_at,
            valid_from=reviewed.valid_from,
            valid_to=reviewed.valid_to,
            observed_at=reviewed.observed_at or ts,
            source_type=reviewed.source_type,
            source_ref=reviewed.source_ref,
            attribution=reviewed.attribution,
            evidence_level=reviewed.evidence_level,
            confidence=reviewed.confidence,
            importance=reviewed.importance,
            status="active",
            supersedes_id=old_memory_id,
            metadata=reviewed.metadata,
            updated_at=ts,
        )
        await self.repo.supersede_memory(old_memory_id, new_mem, updated_at=ts)
        return new_mem

    def _score_memory(self, mem: MemoryOut) -> float:
        ev_w = _EVIDENCE_WEIGHT.get(mem.evidence_level, 0.5)
        return mem.importance * 0.5 + ev_w * 0.3 + mem.confidence * 0.2

    async def recall_grouped(
        self,
        character_id: str,
        query: str,
        max_total_chars: int = 900,
    ) -> dict[str, list[MemoryOut]]:
        """按 scope 分区召回 active 记忆并控制总字符预算；异常时安全降级返回空字典。"""
        quotas = [
            ("self", 3),
            ("user", 3),
            ("shared", 2),
            ("external_perception", 2),
            ("unknown", 2),
        ]
        grouped: dict[str, list[MemoryOut]] = {}
        used_chars = 0

        try:
            for scope, quota in quotas:
                items = await self.repo.recall_memories(
                    character_id=character_id,
                    query=query,
                    scopes=[scope],
                    statuses=("active",),
                    limit=quota * 2,
                )
                if not items:
                    continue
                items.sort(key=lambda m: (self._score_memory(m), m.id), reverse=True)
                picked: list[MemoryOut] = []
                for m in items[:quota]:
                    cost = len(m.content) + 24
                    if used_chars + cost > max_total_chars and used_chars > 0:
                        continue
                    picked.append(m)
                    used_chars += cost
                if picked:
                    grouped[scope] = picked
        except Exception as exc:
            logger.warning("Memory recall_grouped failed (non-fatal) for %s: %s", character_id, exc)
            return {}

        return grouped
