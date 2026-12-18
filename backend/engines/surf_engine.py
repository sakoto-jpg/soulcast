import asyncio
import logging
import random
from typing import Awaitable, Callable
from backend.adapters.bilibili import BiliCandidate, BilibiliAdapter
from backend.adapters.llm import LLMAdapter
from backend.core.character_loader import CharacterLoader
from backend.core.proactive import ProactiveService
from backend.core.prompt_builder import get_now
from backend.db.repository import Repository
from backend.schemas.character import CharacterConfig
from backend.schemas.models import LinkCardOut, SurfItemOut

logger = logging.getLogger(__name__)

BroadcastFn = Callable[[dict], Awaitable[None]]

_SOURCE_TAG_MAP = {
    "self_replay": "直播回放",
    "self_video": "B站投稿",
    "self_dynamic": "B站动态",
    "self_search": "B站切片",
}


class SurfEngine:
    """自主冲浪引擎：看自己的 B 站主号（投稿/合集回放/动态）+ 关键词自搜，静默沉淀见闻并偶发主动分享。"""

    def __init__(
        self,
        repo: Repository,
        loader: CharacterLoader,
        llm: LLMAdapter,
        bilibili: BilibiliAdapter,
        proactive: ProactiveService,
        broadcast: BroadcastFn,
    ):
        self.repo = repo
        self.loader = loader
        self.llm = llm
        self.bilibili = bilibili
        self.proactive = proactive
        self.broadcast = broadcast

    async def tick(
        self,
        character_id: str,
        allow_proactive: bool = True,
        force_share: bool = False,
    ) -> list[SurfItemOut]:
        char = self.loader.get(character_id)
        si = char.surfing_interests
        if not si.enabled:
            return []

        now = get_now(char.meta.timezone)
        created_items: list[SurfItemOut] = []
        share_candidate: tuple[SurfItemOut, str, str] | None = None  # (item, share_msg, tag)

        # 1. 拉取“自己账号”的新投稿 / 合集直播回放 / 空间动态
        self_candidates: list[BiliCandidate] = []
        if si.bilibili_uid.strip():
            uid = si.bilibili_uid.strip()
            replays, videos, dynamics = await asyncio.gather(
                self.bilibili.fetch_user_replay_collections(uid, limit=3),
                self.bilibili.fetch_user_videos(uid, limit=4),
                self.bilibili.fetch_user_dynamics(uid, limit=3),
            )
            self_candidates.extend(replays)
            self_candidates.extend(videos)
            self_candidates.extend(dynamics)

        for ruid in si.replay_uids[:2]:
            if ruid.strip():
                self_candidates.extend(await self.bilibili.fetch_user_videos(ruid.strip(), limit=3))

        # 去重并按发布时间倒序挑最新 1 条未处理的主号内容
        seen_keys: set[str] = set()
        fresh_self: list[BiliCandidate] = []
        for c in sorted(self_candidates, key=lambda x: x.pubdate, reverse=True):
            if c.item_key in seen_keys:
                continue
            seen_keys.add(c.item_key)
            if not await self.repo.has_surf_item(character_id, c.item_key):
                fresh_self.append(c)

        if fresh_self:
            target = fresh_self[0]
            item, want_share, share_msg = await self._digest_candidate(char, target, now.isoformat(), is_self=True)
            if item:
                created_items.append(item)
                await self.broadcast({"type": "surf_item", "data": item.model_dump()})
                if (want_share or force_share) and share_msg:
                    share_candidate = (item, share_msg, target.tag)

        # 2. 关键词自搜（每次随机选 1 个关键词，避免高频风控）
        if si.self_search_keywords:
            kw = random.choice(si.self_search_keywords)
            search_list = await self.bilibili.search_videos(kw, limit=5)
            fresh_search: list[BiliCandidate] = []
            for c in search_list:
                if c.item_key in seen_keys:
                    continue
                seen_keys.add(c.item_key)
                if not await self.repo.has_surf_item(character_id, c.item_key):
                    fresh_search.append(c)

            if fresh_search:
                picked = await self._pick_interesting_search(char, kw, fresh_search)
                if picked is not None:
                    item, want_share, share_msg = await self._digest_candidate(
                        char, picked, now.isoformat(), is_self=False
                    )
                    if item:
                        created_items.append(item)
                        await self.broadcast({"type": "surf_item", "data": item.model_dump()})
                        if share_candidate is None and (want_share or force_share) and share_msg:
                            share_candidate = (item, share_msg, picked.tag)

        # 3. 主动分享破冰（支持 force_share 兜底用最新一条见闻测试卡片）
        if share_candidate is None and force_share:
            recent = created_items or await self.repo.list_recent_surf_items(character_id, hours=72, limit=1)
            if recent:
                top = recent[0]
                fallback_msg = await self._compose_share_message(char, top)
                if fallback_msg:
                    share_candidate = (top, fallback_msg, _SOURCE_TAG_MAP.get(top.source_type, "B站"))

        if share_candidate and (allow_proactive or force_share):
            item, share_msg, tag = share_candidate
            card = LinkCardOut(
                title=item.title,
                url=item.url,
                author=item.author,
                tag=tag,
            )
            sent = await self.proactive.send_proactive(
                character_id=character_id,
                raw_text=share_msg,
                source="proactive_surf",
                force=force_share,
                link_card=card,
            )
            if sent:
                await self.repo.mark_surf_item_shared(item.id)

        return created_items

    async def _pick_interesting_search(
        self,
        char: CharacterConfig,
        keyword: str,
        candidates: list[BiliCandidate],
    ) -> BiliCandidate | None:
        si = char.surfing_interests
        lines = [
            f"{idx}. [{c.author}] {c.title}（简介：{c.desc[:60]}）"
            for idx, c in enumerate(candidates)
        ]
        prompt = f"""你是「{char.meta.name}」，刚刚在 B 站自搜关键词「{keyword}」刷到了以下最新视频：
{chr(10).join(lines)}

你的兴趣偏好：
- 喜欢：{'、'.join(si.like) or '有趣、好玩的内容'}
- 讨厌/过滤：{'、'.join(si.dislike) or '黑泥、无聊、引战内容'}

请选出最让你感兴趣、想点开看或吐槽的 1 条视频编号；如果全都很无聊、引战或不符合兴趣，返回 -1。
严格输出 JSON：{{"selected_index": 0}}"""
        try:
            res = await self.llm.chat_json(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.4,
                max_tokens=80,
            )
            idx = int(res.get("selected_index", -1))
            if 0 <= idx < len(candidates):
                return candidates[idx]
        except Exception as exc:
            logger.warning("Failed to pick search candidate: %s", exc)
        return None

    async def _digest_candidate(
        self,
        char: CharacterConfig,
        cand: BiliCandidate,
        created_at: str,
        is_self: bool,
    ) -> tuple[SurfItemOut | None, bool, str]:
        raw_context = cand.desc
        author = cand.author
        title = cand.title
        if cand.bvid:
            ctx = await self.bilibili.extract_video_context(cand.bvid)
            if ctx.get("content"):
                raw_context = str(ctx["content"])
            if ctx.get("author") and not author:
                author = str(ctx["author"])
            if ctx.get("title") and not title:
                title = str(ctx["title"])

        emo_hint = ""
        if char.tts.emotions:
            emo_keys = "/".join(char.tts.emotions.keys())
            emo_hint = f"每条气泡开头带情绪标签（可选：{emo_keys}），例如 [excited]..."

        perspective = (
            "这是你自己 B 站账号刚刚发布的直播回放/投稿/动态，请站在“我自己刚干完这件事”的第一人称视角记下核心内容，以便和现实近况对齐。"
            if is_self
            else "这是你在 B 站自搜刷到的视频/切片，请站在第一人称视角记下你看到的内容和感想。"
        )

        prompt = f"""你是「{char.meta.name}」。{perspective}

# 你的分享风格
{char.surfing_interests.share_style or '自然口语吐槽，不写正式内容摘要'}

# 内容信息
- 标题：{title}
- UP主：{author or char.meta.name}
- 提取素材：
{raw_context[:2200] or title}

# 输出要求
严格输出一个 JSON 对象：
{{
  "summary": "40到90字的第一人称简短见闻/记忆，自然口语化，记住关键话题和梗",
  "want_to_share": false,
  "share_message": "如果 want_to_share 为 true，写 1～2 句发给对方的纯口语吐槽或安利（可用 || 拆短气泡，不要写网址因为卡片会自动附带，{emo_hint}）；否则留空"
}}
注意：大多数时候（约 65%）静默记下见闻即可（want_to_share 设为 false）；只有觉得特别好玩、离谱或刚下播很想找对方聊聊时设为 true。"""

        try:
            data = await self.llm.chat_json(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.8,
                max_tokens=360,
            )
            summary = str(data.get("summary") or f"在B站看到了《{title}》").strip()
            want_share = bool(data.get("want_to_share"))
            share_msg = str(data.get("share_message") or "").strip()
        except Exception as exc:
            logger.warning("Surf digest LLM failed for %s: %s", cand.item_key, exc)
            summary = f"在B站刷到了《{title}》"
            want_share = False
            share_msg = ""

        item = await self.repo.add_surf_item(
            character_id=char.meta.id,
            source_type=cand.source_type,
            item_key=cand.item_key,
            title=title or cand.item_key,
            url=cand.url,
            author=author or char.meta.name,
            summary=summary,
            created_at=created_at,
            shared=False,
        )
        return item, want_share, share_msg

    async def _compose_share_message(self, char: CharacterConfig, item: SurfItemOut) -> str:
        emo_hint = ""
        if char.tts.emotions:
            emo_keys = "/".join(char.tts.emotions.keys())
            emo_hint = f"每条气泡开头带情绪标签（可选：{emo_keys}）"
        prompt = f"""你是「{char.meta.name}」，想把刚在 B 站看到的这条内容分享给对方：
标题：{item.title}
你的印象：{item.summary}
分享风格：{char.surfing_interests.share_style or '自然口语吐槽'}
请直接输出 1～2 句纯口语分享台词（可用 || 拆短气泡，不要写链接，{emo_hint}）。"""
        try:
            return (await self.llm.chat(messages=[{"role": "user", "content": prompt}], max_tokens=160)).strip()
        except Exception:
            return f"刚在B站看到这个，快点开看看！"
