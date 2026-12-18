from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from backend.core.memory_consolidator import MemoryConsolidator
from backend.db.repository import Repository
from backend.schemas.models import MemoryCandidate, MemoryOut

logger = logging.getLogger(__name__)


@dataclass
class IngestReport:
    saved: list[MemoryOut] = field(default_factory=list)
    merged_memories: list[MemoryOut] = field(default_factory=list)
    merged: int = 0
    disputed: int = 0
    superseded: int = 0
    skipped: int = 0
    failed: int = 0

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

    def __init__(self, repo: Repository, consolidator: MemoryConsolidator | None = None):
        self.repo = repo
        self.consolidator = consolidator

    @staticmethod
    def build_candidate_safe(raw: dict, **defaults) -> MemoryCandidate | None:
        """对 LLM 返回的候选字典逐条做字段归一化与容错构造，避免非法枚举值中断整批任务。"""
        if not isinstance(raw, dict):
            return None
        try:
            content = str(raw.get("content") or defaults.get("content") or "").strip()
            if len(content) < 4:
                return None

            raw_scope = str(raw.get("scope") or defaults.get("scope") or "unknown").strip().lower()
            scope = raw_scope if raw_scope in _VALID_SCOPES else "unknown"

            raw_type = str(raw.get("mem_type") or defaults.get("mem_type") or "fact").strip().lower()
            mem_type = raw_type if raw_type in _VALID_TYPES else "fact"

            raw_ev = str(raw.get("evidence_level") or defaults.get("evidence_level") or "inference").strip().lower()
            evidence = raw_ev if raw_ev in _VALID_EVIDENCE else "inference"

            def _safe_float(val, fallback: float) -> float:
                try:
                    return max(0.0, min(1.0, float(val)))
                except (TypeError, ValueError):
                    return fallback

            confidence = _safe_float(raw.get("confidence", defaults.get("confidence", 0.6)), 0.6)
            importance = _safe_float(raw.get("importance", defaults.get("importance", 0.5)), 0.5)

            meta = dict(defaults.get("metadata") or {})
            if isinstance(raw.get("metadata"), dict):
                meta.update(raw["metadata"])

            return MemoryCandidate(
                scope=scope,  # type: ignore[arg-type]
                mem_type=mem_type,  # type: ignore[arg-type]
                content=content,
                event_at=str(raw.get("event_at") if raw.get("event_at") is not None else defaults.get("event_at", "")).strip(),
                valid_from=str(raw.get("valid_from") or defaults.get("valid_from") or "").strip(),
                valid_to=str(raw.get("valid_to") or defaults.get("valid_to") or "").strip(),
                observed_at=str(raw.get("observed_at") or defaults.get("observed_at") or "").strip(),
                source_type=str(raw.get("source_type") or defaults.get("source_type") or "legacy").strip(),
                source_ref=str(raw.get("source_ref") or defaults.get("source_ref") or "").strip(),
                attribution=str(raw.get("attribution") or defaults.get("attribution") or "unknown").strip(),
                evidence_level=evidence,  # type: ignore[arg-type]
                confidence=confidence,
                importance=importance,
                metadata=meta,
            )
        except Exception as exc:
            logger.warning("Skipping malformed memory candidate (%s): %r", exc, raw)
            return None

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

    async def _merge_into_existing(
        self,
        character_id: str,
        existing: MemoryOut,
        reviewed: MemoryCandidate,
        ts: str,
    ) -> tuple[bool, MemoryOut]:
        """将新来源挂载到已有记忆并按多来源规则强化置信度与证据等级。"""
        old_w = _EVIDENCE_WEIGHT.get(existing.evidence_level, 0.5)
        new_w = _EVIDENCE_WEIGHT.get(reviewed.evidence_level, 0.5)
        upgraded_ev = reviewed.evidence_level if new_w > old_w else None
        boosted_conf = min(0.98, round(max(existing.confidence, reviewed.confidence) + 0.06, 3))
        boosted_imp = min(0.95, round(max(existing.importance, reviewed.importance) + 0.04, 3))

        return await self.repo.attach_memory_source(
            character_id=character_id,
            memory_id=existing.id,
            source_type=reviewed.source_type,
            source_ref=reviewed.source_ref,
            evidence_level=reviewed.evidence_level,
            observed_at=reviewed.observed_at or ts,
            snippet=reviewed.content,
            metadata=reviewed.metadata,
            updated_at=ts,
            new_confidence=boosted_conf,
            new_importance=boosted_imp,
            upgraded_evidence=upgraded_ev,
        )

    async def ingest_candidates_with_report(
        self,
        character_id: str,
        candidates: list[MemoryCandidate],
        now_iso: str | None = None,
    ) -> IngestReport:
        """批量审核、多来源合并、冲突检测并正式写入记忆。"""
        ts = now_iso or datetime.now(timezone.utc).isoformat()
        report = IngestReport()
        for raw in candidates:
            reviewed = self.review_candidate(raw)
            if reviewed is None:
                report.skipped += 1
                continue
            try:
                # 1. 精确/规范化重复：同来源幂等跳过，不同来源追加到 memory_sources 强化认知
                dup = await self.repo.find_duplicate_memory(
                    character_id=character_id,
                    scope=reviewed.scope,
                    source_ref=reviewed.source_ref,
                    content=reviewed.content,
                )
                if dup is not None:
                    attached, merged_mem = await self._merge_into_existing(character_id, dup, reviewed, ts)
                    report.merged_memories.append(merged_mem)
                    if attached:
                        report.merged += 1
                    else:
                        report.skipped += 1
                    continue

                # 2. 保守型关系判定（仅对同角色、同 scope 且有关键词重叠的已有 active 记忆）
                if self.consolidator is not None and reviewed.scope in ("self", "user", "shared"):
                    related = await self.repo.recall_relevant(
                        character_id=character_id,
                        query=reviewed.content,
                        scopes=[reviewed.scope],
                        statuses=("active",),
                        limit=3,
                    )
                    if related:
                        decision = await self.consolidator.evaluate(reviewed, related)
                        target = next((m for m in related if m.id == decision.target_id), None)

                        if decision.action == "corroborate" and target is not None:
                            attached, merged_mem = await self._merge_into_existing(character_id, target, reviewed, ts)
                            report.merged_memories.append(merged_mem)
                            if attached:
                                report.merged += 1
                            else:
                                report.skipped += 1
                            continue

                        if decision.action == "supersede" and target is not None:
                            # 只有强直接证据允许自动 supersede，弱证据降级为 conflict 交由后续裁决
                            if reviewed.evidence_level in ("direct_statement", "subtitle"):
                                new_mem = await self.supersede(
                                    character_id=character_id,
                                    old_memory_id=target.id,
                                    new_candidate=reviewed,
                                    now_iso=ts,
                                )
                                if new_mem is not None:
                                    report.saved.append(new_mem)
                                    report.superseded += 1
                                    continue
                            else:
                                decision.action = "conflict"

                        if decision.action == "conflict" and target is not None:
                            new_mem = await self.repo.create_disputed_pair_atomic(
                                character_id=character_id,
                                existing_memory_id=target.id,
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
                                metadata=reviewed.metadata,
                                reason=decision.reason,
                            )
                            report.saved.append(new_mem)
                            report.disputed += 1
                            continue

                # 3. 默认独立入库（distinct）：未知 valid_from 保持空值，绝不用入库时间冒充事实开始时间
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
                report.saved.append(mem)
            except Exception as exc:
                report.failed += 1
                logger.warning("Failed to ingest memory candidate for %s: %s", character_id, exc)
        return report

    async def mark_disputed(
        self,
        character_id: str,
        memory_a_id: int,
        memory_b_id: int,
        reason: str = "",
        now_iso: str | None = None,
    ) -> None:
        ts = now_iso or datetime.now(timezone.utc).isoformat()
        await self.repo.mark_memories_disputed(character_id, memory_a_id, memory_b_id, reason, updated_at=ts)

    async def expire(
        self,
        character_id: str,
        memory_id: int,
        valid_to: str | None = None,
        now_iso: str | None = None,
    ) -> MemoryOut | None:
        ts = now_iso or datetime.now(timezone.utc).isoformat()
        return await self.repo.expire_memory(character_id, memory_id, valid_to=valid_to or ts, updated_at=ts)

    async def ingest_candidates(
        self,
        character_id: str,
        candidates: list[MemoryCandidate],
        now_iso: str | None = None,
    ) -> list[MemoryOut]:
        """兼容接口：返回成功写入的记忆列表。"""
        report = await self.ingest_candidates_with_report(character_id, candidates, now_iso=now_iso)
        return report.saved

    async def supersede(
        self,
        character_id: str,
        old_memory_id: int,
        new_candidate: MemoryCandidate,
        now_iso: str | None = None,
    ) -> MemoryOut | None:
        """在单事务内校验归属后用新证据修正旧记忆：保留旧记录并标记为 superseded，建立 supersedes_id 链。"""
        ts = now_iso or datetime.now(timezone.utc).isoformat()
        reviewed = self.review_candidate(new_candidate)
        if reviewed is None:
            return None
        # 仅当显式给出 valid_from/event_at 或来自实时聊天明确转变时才记录 valid_from，未知历史时间保持留空
        eff_valid_from = (
            reviewed.valid_from
            or reviewed.event_at
            or (ts if reviewed.source_type == "chat" else "")
        )
        return await self.repo.supersede_memory_atomic(
            character_id=character_id,
            old_memory_id=old_memory_id,
            mem_type=reviewed.mem_type,
            content=reviewed.content,
            created_at=ts,
            scope=reviewed.scope,
            event_at=reviewed.event_at,
            valid_from=eff_valid_from,
            valid_to=reviewed.valid_to,
            observed_at=reviewed.observed_at or ts,
            source_type=reviewed.source_type,
            source_ref=reviewed.source_ref,
            attribution=reviewed.attribution,
            evidence_level=reviewed.evidence_level,
            confidence=reviewed.confidence,
            importance=reviewed.importance,
            metadata=reviewed.metadata,
        )

    def _score_memory(self, mem: MemoryOut) -> float:
        ev_w = _EVIDENCE_WEIGHT.get(mem.evidence_level, 0.5)
        return mem.importance * 0.5 + ev_w * 0.3 + mem.confidence * 0.2

    async def recall_profile(self, character_id: str, limit: int = 2) -> list[MemoryOut]:
        """获取少量高重要性稳定长期档案（Profile），与话题相关检索分离。"""
        try:
            return await self.repo.recall_profile(character_id=character_id, limit=limit)
        except Exception as exc:
            logger.warning("Memory recall_profile failed (non-fatal) for %s: %s", character_id, exc)
            return []

    async def recall_grouped(
        self,
        character_id: str,
        query: str,
        max_total_chars: int = 900,
        include_profile: bool = False,
    ) -> dict[str, list[MemoryOut]]:
        """按 scope 仅召回与当前话题相关的 active 记忆（无命中返回空），可选叠加少量多来源确认的稳定 Profile。"""
        quotas = [
            ("self", 3),
            ("user", 3),
            ("shared", 2),
            ("external_perception", 2),
            ("unknown", 2),
        ]
        grouped: dict[str, list[MemoryOut]] = {}
        seen_ids: set[int] = set()
        used_chars = 0

        try:
            for scope, quota in quotas:
                items = await self.repo.recall_relevant(
                    character_id=character_id,
                    query=query,
                    scopes=[scope],
                    statuses=("active",),
                    limit=quota * 2,
                )
                if not items:
                    continue
                items.sort(key=lambda m: (self._score_memory(m) + min(0.15, (m.source_count - 1) * 0.05), m.id), reverse=True)
                picked: list[MemoryOut] = []
                for m in items[:quota]:
                    cost = len(m.content) + 24
                    if used_chars + cost > max_total_chars and used_chars > 0:
                        continue
                    picked.append(m)
                    seen_ids.add(m.id)
                    used_chars += cost
                if picked:
                    grouped[scope] = picked

            if include_profile:
                profiles = await self.recall_profile(character_id, limit=2)
                for pm in profiles:
                    if pm.id in seen_ids:
                        continue
                    cost = len(pm.content) + 24
                    if used_chars + cost > max_total_chars and used_chars > 0:
                        continue
                    grouped.setdefault(pm.scope, []).append(pm)
                    seen_ids.add(pm.id)
                    used_chars += cost
        except Exception as exc:
            logger.warning("Memory recall_grouped failed (non-fatal) for %s: %s", character_id, exc)
            return {}

        return grouped
