from datetime import datetime, timedelta, timezone
import logging
import random
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from backend.core.character_loader import CharacterLoader
from backend.engines.life_engine import LifeEngine

logger = logging.getLogger(__name__)


class LifeScheduler:
    """按角色独立的随机间隔生活动态调度器。"""

    def __init__(
        self,
        scheduler: AsyncIOScheduler,
        life_engine: LifeEngine,
        loader: CharacterLoader,
        default_character_id: str,
        enabled: bool = True,
        min_minutes: int = 90,
        max_minutes: int = 210,
        has_api_key_fn=None,
    ):
        self.scheduler = scheduler
        self.life_engine = life_engine
        self.loader = loader
        self.default_character_id = default_character_id
        self.enabled = enabled
        self.min_minutes = min_minutes
        self.max_minutes = max(min_minutes, max_minutes)
        self.has_api_key_fn = has_api_key_fn or (lambda: True)

    def _job_id(self, character_id: str) -> str:
        return f"life_tick:{character_id}"

    def compute_next_delay_seconds(self) -> int:
        low = max(5, int(self.min_minutes))
        high = max(low, int(self.max_minutes))
        if low == high:
            return low * 60
        return random.randint(low * 60, high * 60)

    def schedule_character(self, character_id: str) -> datetime | None:
        job_id = self._job_id(character_id)
        if not self.enabled:
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)
            return None

        delay_sec = self.compute_next_delay_seconds()
        run_at = datetime.now(timezone.utc) + timedelta(seconds=delay_sec)

        async def _run_and_reschedule() -> None:
            try:
                if self.has_api_key_fn():
                    await self.life_engine.tick(character_id)
            except Exception as exc:
                logger.warning("Scheduled random life tick failed for %s: %s", character_id, exc)
            finally:
                if self.enabled:
                    self.schedule_character(character_id)

        self.scheduler.add_job(
            _run_and_reschedule,
            "date",
            run_date=run_at,
            id=job_id,
            replace_existing=True,
        )
        logger.info(
            "Scheduled next life tick for '%s' in %.1f min (at %s)",
            character_id,
            delay_sec / 60.0,
            run_at.isoformat(timespec="seconds"),
        )
        return run_at

    def reschedule_all(self) -> dict[str, str]:
        # 清理不再存在或已禁用的旧任务
        for job in list(self.scheduler.get_jobs()):
            if job.id.startswith("life_tick:"):
                self.scheduler.remove_job(job.id)

        if not self.enabled:
            return {}

        cids = self.loader.list_ids() or [self.default_character_id]
        scheduled: dict[str, str] = {}
        for cid in cids:
            run_at = self.schedule_character(cid)
            if run_at:
                scheduled[cid] = run_at.isoformat(timespec="seconds")
        return scheduled

    def update_config(self, enabled: bool, min_minutes: int, max_minutes: int) -> None:
        self.enabled = enabled
        self.min_minutes = min_minutes
        self.max_minutes = max(min_minutes, max_minutes)
        self.reschedule_all()

    def get_next_runs(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for job in self.scheduler.get_jobs():
            if job.id.startswith("life_tick:") and job.next_run_time:
                cid = job.id.split(":", 1)[1]
                result[cid] = job.next_run_time.isoformat(timespec="seconds")
        return result
