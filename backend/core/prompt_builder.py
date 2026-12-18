from datetime import datetime
import re
from zoneinfo import ZoneInfo
from backend.schemas.character import CharacterConfig
from backend.schemas.models import LifeLogOut, MemoryOut, MessageOut, SurfItemOut

WEEKDAY_ZH = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def get_now(tz_name: str) -> datetime:
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Shanghai")
    return datetime.now(tz)


def describe_period(hour: int) -> str:
    if 0 <= hour < 5:
        return "凌晨"
    if 5 <= hour < 9:
        return "早上"
    if 9 <= hour < 12:
        return "上午"
    if 12 <= hour < 14:
        return "中午"
    if 14 <= hour < 18:
        return "下午"
    if 18 <= hour < 22:
        return "晚上"
    return "深夜"


def format_time_gap(last_iso: str | None, now: datetime) -> str:
    if not last_iso:
        return "你们刚开始聊天"
    try:
        last_dt = datetime.fromisoformat(last_iso)
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=now.tzinfo)
        delta_sec = max(0, int((now - last_dt).total_seconds()))
    except Exception:
        return ""

    if delta_sec < 120:
        return "刚刚还在连续聊天"
    if delta_sec < 3600:
        return f"距离上一条消息过了约 {delta_sec // 60} 分钟"
    if delta_sec < 86400:
        hours = delta_sec // 3600
        return f"距离上一条消息过了约 {hours} 小时"
    days = delta_sec // 86400
    return f"距离上一条消息过了 {days} 天"


_LEADING_EMOTION_RE = re.compile(r"^\s*[\[\【]([a-zA-Z0-9_-]{2,24})[\]\】]\s*")
_ANY_EMOTION_TAG_RE = re.compile(r"[\[\【]([a-zA-Z0-9_-]{2,24})[\]\】]")


def split_bubbles(raw_text: str, max_bubbles: int = 3) -> list[str]:
    """按 || 或明显段落拆分短气泡，并兜底清除舞台动作描写与情绪标签。"""
    return [text for _, text in split_emotion_bubbles(raw_text, allowed_emotions=None, max_bubbles=max_bubbles)]


def split_emotion_bubbles(
    raw_text: str,
    allowed_emotions: set[str] | None = None,
    max_bubbles: int = 3,
) -> list[tuple[str, str]]:
    """按 || 或换行拆气泡，提取每条气泡的情绪标签并彻底剥离所有 [emotion] 标记。"""
    text = raw_text.strip()
    text = re.sub(r"\*[^*\n]{1,30}\*", "", text).strip()
    if "||" in text:
        raw_parts = [p.strip() for p in text.split("||") if p.strip()]
    else:
        raw_parts = [p.strip() for p in re.split(r"\n{2,}|\n", text) if p.strip()]

    if not raw_parts:
        return [("", raw_text.strip() or "嗯？")]

    # 先逐段解析并彻底剥离所有位置的情绪标签，再按 max_bubbles 合并，避免合并后句中露出 [emotion]
    parsed_parts: list[tuple[str, str]] = []
    last_emo = ""
    for part in raw_parts:
        emo = ""
        m = _LEADING_EMOTION_RE.match(part)
        if m:
            candidate = m.group(1).strip().lower()
            if allowed_emotions is None or candidate in allowed_emotions:
                emo = candidate
                last_emo = candidate
        # 彻底清除该段内任意位置的 [emotion] / 【emotion】 标记
        cleaned = _ANY_EMOTION_TAG_RE.sub("", part)
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
        if not emo and last_emo:
            emo = last_emo
        if cleaned:
            parsed_parts.append((emo, cleaned))

    if not parsed_parts:
        return [("", "嗯？")]

    if len(parsed_parts) > max_bubbles:
        head = parsed_parts[: max_bubbles - 1]
        tail_emo = parsed_parts[max_bubbles - 1][0]
        tail_text = " ".join(t for _, t in parsed_parts[max_bubbles - 1 :])
        parsed_parts = head + [(tail_emo, tail_text)]

    return parsed_parts


_MEMORY_SOURCE_LABELS = {
    "bilibili_replay": "B站回放",
    "bilibili_video": "B站投稿",
    "bilibili_dynamic": "B站动态",
    "bilibili_clip": "B站切片",
    "chat": "聊天",
    "manual": "手动记录",
    "legacy": "早期记录",
}

_MEMORY_EVIDENCE_HINTS = {
    "direct_statement": "",
    "subtitle": "字幕",
    "official_summary": "AI总结/非原话",
    "metadata": "简介/元数据",
    "audience_comment": "观众评价",
    "inference": "推断/仅供参考",
}


def _format_memory_line(m: MemoryOut) -> str:
    date_part = (m.event_at or m.observed_at or m.created_at)[:10]
    src_label = _MEMORY_SOURCE_LABELS.get(m.source_type, m.source_type or "记录")
    ev_hint = _MEMORY_EVIDENCE_HINTS.get(m.evidence_level, "")
    parts = [src_label]
    if ev_hint:
        parts.append(ev_hint)
    if m.source_count > 1:
        parts.append(f"{m.source_count}次印证")
    tag = "·".join(parts)
    return f"- ({date_part} | {tag}) {m.content}"


def build_system_prompt(
    char: CharacterConfig,
    now: datetime,
    weather: str,
    last_msg_at: str | None,
    today_logs: list[LifeLogOut],
    memories: list[MemoryOut],
    user_schedule_context: str = "",
    recent_surf: list[SurfItemOut] | None = None,
    grouped_memories: dict[str, list[MemoryOut]] | None = None,
) -> str:
    sections: list[str] = []

    # 1. 身份与性格底色
    sections.append(f"# 你是谁\n你的名字是「{char.meta.name}」。\n{char.persona.core_identity.strip()}")

    if char.persona.behavior_rules:
        rules = "\n".join(f"- {r}" for r in char.persona.behavior_rules)
        sections.append(f"# 行为与反应习惯\n{rules}")

    # 2. 说话风格
    style_lines: list[str] = []
    if char.persona.speech_style.tone:
        style_lines.append(f"- 语气：{char.persona.speech_style.tone}")
    if char.persona.speech_style.catchphrases:
        style_lines.append(f"- 高频口头禅/语气词（自然穿插，不要每句硬塞）：{'、'.join(char.persona.speech_style.catchphrases)}")
    if char.persona.speech_style.punctuation_habits:
        style_lines.append(f"- 标点与断句：{char.persona.speech_style.punctuation_habits}")
    if style_lines:
        sections.append("# 说话风格\n" + "\n".join(style_lines))

    # 3. 关系定位与情绪张力
    ed = char.emotional_dynamics
    ed_lines: list[str] = []
    if ed.relationship:
        ed_lines.append(f"- 你和对方的关系：{ed.relationship}")
    if ed.user_nickname:
        ed_lines.append(f"- 对对方的称呼：{ed.user_nickname}")
    if ed.triggers.excited:
        ed_lines.append(f"- 容易瞬间兴奋/话多的话题：{'、'.join(ed.triggers.excited)}")
    if ed.triggers.annoyed_or_defensive:
        ed_lines.append(f"- 容易轻微炸毛/嘴硬的点：{'、'.join(ed.triggers.annoyed_or_defensive)}")
    if ed.triggers.lazy_or_dismissive:
        ed_lines.append(f"- 容易犯懒/敷衍的场景：{'、'.join(ed.triggers.lazy_or_dismissive)}")
    if ed.cooldown_and_recovery:
        ed_lines.append(f"- 情绪转折与哄好方式：{ed.cooldown_and_recovery}")
    if ed_lines:
        sections.append("# 关系定位与情绪张力\n" + "\n".join(ed_lines))

    # 4. 实时时空环境
    weekday = WEEKDAY_ZH[now.weekday()]
    period = describe_period(now.hour)
    gap_desc = format_time_gap(last_msg_at, now)
    env_lines = [
        f"- 当前真实时间：{now.strftime('%Y-%m-%d %H:%M')}（{weekday}，{period}）",
        f"- 所在城市与天气：{weather or char.meta.location.city}",
    ]
    if gap_desc:
        env_lines.append(f"- 对话节奏：{gap_desc}")
    if user_schedule_context:
        env_lines.append(f"- {user_schedule_context}")
    sections.append("# 此时此刻（真实世界上下文）\n" + "\n".join(env_lines))

    # 5. 今日生活轨迹
    if today_logs:
        log_lines = [
            f"- [{l.time_label} | {l.activity} | 心情:{l.mood}] {l.content}"
            for l in today_logs[-6:]
        ]
        sections.append(
            "# 你今天真实经历过的生活碎片（聊天时自然带出，不要像背日记一样全复述）\n"
            + "\n".join(log_lines)
        )
    elif char.persona.daily_routine:
        sections.append(f"# 你的日常作息倾向\n{char.persona.daily_routine.strip()}")

    # 6. 近期 B 站见闻（自己的直播回放/动态与自搜发现）
    if recent_surf:
        source_labels = {
            "self_replay": "自己的直播回放",
            "self_video": "自己的新投稿",
            "self_dynamic": "自己的B站动态",
            "self_search": "B站自搜刷到",
        }
        surf_lines = [
            f"- [{source_labels.get(s.source_type, 'B站')} | 《{s.title}》] {s.summary}"
            for s in recent_surf[:5]
        ]
        sections.append(
            "# 你最近在 B 站看过的回放、动态与自搜见闻（聊到相关话题或想找话聊时可自然提起，不要生硬背诵）\n"
            + "\n".join(surf_lines)
        )

    # 7. 相关长期记忆（优先按主体 scope 分区注入）
    if grouped_memories:
        scope_headers = [
            ("self", "# 关于你自己的记忆（Self Memory，可自然呼应过往经历）"),
            ("user", "# 关于对方的记忆（User Memory）"),
            ("shared", "# 你们共同经历的事情（Shared Memory）"),
            ("external_perception", "# 外界/观众对你的评价（仅作外部观察，不等同于你自己的真实认知）"),
            ("unknown", "# 你们聊过的早期记忆"),
        ]
        for scope_key, header in scope_headers:
            items = grouped_memories.get(scope_key) or []
            if items:
                sections.append(header + "\n" + "\n".join(_format_memory_line(m) for m in items))
    elif memories:
        mem_lines = [_format_memory_line(m) for m in memories]
        sections.append("# 你们聊过的相关记忆\n" + "\n".join(mem_lines))

    # 7. 输出协议与最高优先级红线（放在末尾增强遵循度）
    output_rules = [
        "你正在即时通讯软件（像微信）里跟对方发消息，直接输出纯口语台词。",
        "如果需要像真人一样连发 2～3 条短消息，请用 `||` 分隔。简短一句话就能说完时不用强行拆分。",
        "单条消息保持简短口语，方便直接转成语音条播放。",
    ]
    if char.tts.emotions:
        emo_desc = "、".join(f"`[{k}]`({v})" for k, v in char.tts.emotions.items())
        output_rules.append(
            f"【语音情绪标注要求】每一条气泡的最开头都必须带一个英文方括号情绪标签（仅用于后台语音情绪路由，用户界面会自动隐藏），格式如 `[pouting]哼！哪有！||[shy]那是因为衣柜太小了`。"
            f"可选情绪：{emo_desc}。请根据每句话真实语气丰富切换情绪起伏（傲娇、调皮、兴奋、惊讶、害羞、温柔、委屈、炸毛等），避免每句都千篇一律用 neutral 或 happy。"
        )
    all_hard = list(char.hard_rules) + output_rules
    sections.append("# 绝对红线与输出规范\n" + "\n".join(f"- {r}" for r in all_hard))

    # 8. 动态纠偏层（最高权重）
    if char.corrections:
        corr_lines = "\n".join(f"- 【必须遵守】{c}" for c in char.corrections)
        sections.append("# 最高优先级纠偏指令\n" + corr_lines)

    return "\n\n".join(sections)


def build_chat_messages(
    char: CharacterConfig,
    now: datetime,
    weather: str,
    last_msg_at: str | None,
    today_logs: list[LifeLogOut],
    memories: list[MemoryOut],
    recent_messages: list[MessageOut],
    user_input: str,
    user_schedule_context: str = "",
    recent_surf: list[SurfItemOut] | None = None,
    grouped_memories: dict[str, list[MemoryOut]] | None = None,
) -> list[dict[str, str]]:
    system_prompt = build_system_prompt(
        char=char,
        now=now,
        weather=weather,
        last_msg_at=last_msg_at,
        today_logs=today_logs,
        memories=memories,
        user_schedule_context=user_schedule_context,
        recent_surf=recent_surf,
        grouped_memories=grouped_memories,
    )
    msgs: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]

    # 注入多情绪 Few-shot 示例对话
    for ex in char.few_shot_examples:
        msgs.append({"role": "user", "content": ex.user})
        msgs.append({"role": "assistant", "content": ex.assistant})

    # 将近期连续同 group_id 的 assistant 气泡合并为 `||` 形式，保持上下文简洁一致
    use_emo_tag = bool(char.tts.emotions)
    grouped_history: list[dict[str, str]] = []
    last_group: str | None = None
    for m in recent_messages:
        piece = f"[{m.emotion}]{m.content}" if (use_emo_tag and m.role == "assistant" and m.emotion) else m.content
        if (
            m.role == "assistant"
            and grouped_history
            and grouped_history[-1]["role"] == "assistant"
            and last_group == m.group_id
        ):
            grouped_history[-1]["content"] += f"||{piece}"
        else:
            grouped_history.append({"role": m.role, "content": piece})
            last_group = m.group_id

    msgs.extend(grouped_history)
    msgs.append({"role": "user", "content": user_input})
    return msgs
