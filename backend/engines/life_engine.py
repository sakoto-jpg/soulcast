import logging
from typing import Awaitable, Callable
from backend.adapters.llm import LLMAdapter
from backend.adapters.weather import WeatherAdapter
from backend.core.character_loader import CharacterLoader
from backend.core.proactive import ProactiveService
from backend.core.prompt_builder import WEEKDAY_ZH, describe_period, get_now
from backend.core.runtime_config import UserSchedule, format_user_schedule_context
from backend.db.repository import Repository
from backend.schemas.models import LifeLogOut

logger = logging.getLogger(__name__)

BroadcastFn = Callable[[dict], Awaitable[None]]


class LifeEngine:
    """后台生活模拟引擎：定时生成连贯的日常状态与生活碎片，偶尔触发主动搭话。"""

    def __init__(
        self,
        repo: Repository,
        loader: CharacterLoader,
        llm: LLMAdapter,
        weather: WeatherAdapter,
        proactive: ProactiveService,
        broadcast: BroadcastFn,
        get_user_schedule: Callable[[], UserSchedule] | None = None,
    ):
        self.repo = repo
        self.loader = loader
        self.llm = llm
        self.weather = weather
        self.proactive = proactive
        self.broadcast = broadcast
        self.get_user_schedule = get_user_schedule

    async def tick(self, character_id: str, allow_proactive: bool = True, force_proactive: bool = False) -> LifeLogOut:
        char = self.loader.get(character_id)
        now = get_now(char.meta.timezone)
        today_str = now.strftime("%Y-%m-%d")
        time_label = now.strftime("%H:%M")
        weekday = WEEKDAY_ZH[now.weekday()]
        period = describe_period(now.hour)

        weather_str = await self.weather.get_summary(char.meta.location)
        today_logs = await self.repo.list_life_logs(character_id, today_str)
        recent_surf = await self.repo.list_recent_surf_items(character_id, hours=36, limit=3)

        logs_text = (
            "\n".join(f"- {l.time_label} [{l.activity} / {l.mood}] {l.content}" for l in today_logs)
            if today_logs
            else "（今天还没有记录，这是今天第一条）"
        )
        surf_block = ""
        if recent_surf:
            surf_lines = "\n".join(f"- 《{s.title}》：{s.summary}" for s in recent_surf)
            surf_block = f"\n\n# 你最近在 B 站看过的回放/动态或刷到的内容（可自然参考，不必强行提）\n{surf_lines}"

        user_sched_line = (
            f"\n- {format_user_schedule_context(self.get_user_schedule(), now)}"
            if self.get_user_schedule
            else ""
        )

        prompt = f"""你是「{char.meta.name}」。请以第一人称视角，结合你的人设、当前时间和天气，生成此刻正在发生的一条简短生活碎片（内部生活日志）。

# 人设与作息倾向
{char.persona.core_identity.strip()}
日常作息：{char.persona.daily_routine.strip()}

# 当前现实环境
- 时间：{today_str} {time_label}（{weekday}，{period}）
- 天气：{weather_str or char.meta.location.city}{user_sched_line}

# 今天之前发生的事
{logs_text}{surf_block}

# 输出要求
严格输出一个 JSON 对象，不要附加任何解释或 Markdown 之外的文字，字段如下：
{{
  "mood": "2到4字的当前心情，如：犯困、嘴馋、悠闲、小烦躁",
  "activity": "3到8字的当前状态，显示在聊天顶部栏，如：赖床刷手机、喝热奶茶摸鱼",
  "content": "25到60字的第一人称生活碎碎念，自然连贯、有烟火气（偶尔可以有小插曲如外卖洒了、鼻塞、突然想吃辣）",
  "want_to_message": false,
  "proactive_message": "如果 want_to_message 为 true，写 1～2 句想发给对方的话（可用 || 拆短气泡，纯口语无旁白）；否则留空字符串"
}}
注意：大多数时候（约 75% 概率）安静过自己的日子即可，将 want_to_message 设为 false；只有遇到特别想吐槽、嘴馋、无聊或小插曲时才设为 true。"""

        data = await self.llm.chat_json(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.9,
            max_tokens=320,
        )

        mood = str(data.get("mood") or "平静").strip()[:12]
        activity = str(data.get("activity") or "发呆中").strip()[:20]
        content = str(data.get("content") or "这会儿有点懒洋洋的。").strip()

        log = await self.repo.add_life_log(
            character_id=character_id,
            log_date=today_str,
            time_label=time_label,
            mood=mood,
            activity=activity,
            content=content,
            weather_snapshot=weather_str,
            created_at=now.isoformat(),
        )
        await self.broadcast({"type": "life_log", "data": log.model_dump()})

        want_msg = bool(data.get("want_to_message"))
        proactive_text = str(data.get("proactive_message") or "").strip()
        if (allow_proactive and want_msg and proactive_text) or (force_proactive and proactive_text):
            await self.proactive.send_proactive(
                character_id=character_id,
                raw_text=proactive_text,
                source="proactive_life",
                force=force_proactive,
            )

        return log
