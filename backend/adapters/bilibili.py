from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import logging
import re
import time
import urllib.parse
from typing import Any
import httpx
from backend.core.runtime_config import normalize_bilibili_cookie

logger = logging.getLogger(__name__)

_MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def compute_mixin_key(orig: str) -> str:
    return "".join(orig[i] for i in _MIXIN_KEY_ENC_TAB if i < len(orig))[:32]


def sign_wbi_params(params: dict[str, Any], img_key: str, sub_key: str, wts: int | None = None) -> dict[str, Any]:
    mixin_key = compute_mixin_key(img_key + sub_key)
    signed = dict(params)
    signed["wts"] = int(time.time()) if wts is None else int(wts)
    sorted_items = sorted(signed.items(), key=lambda kv: kv[0])
    filtered = [
        (k, "".join(ch for ch in str(v) if ch not in "!'()*"))
        for k, v in sorted_items
    ]
    query = urllib.parse.urlencode(filtered)
    signed["w_rid"] = hashlib.md5((query + mixin_key).encode("utf-8")).hexdigest()
    return signed


def sample_long_text(text: str, max_chars: int = 2000) -> str:
    """对长字幕做首/中/尾均匀抽样，控制喂给 LLM 的长度。"""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    head_len = int(max_chars * 0.4)
    mid_len = int(max_chars * 0.3)
    tail_len = max_chars - head_len - mid_len
    mid_start = max(head_len, (len(cleaned) - mid_len) // 2)
    return (
        cleaned[:head_len]
        + " …… "
        + cleaned[mid_start : mid_start + mid_len]
        + " …… "
        + cleaned[-tail_len:]
    )


@dataclass
class BiliCandidate:
    source_type: str  # self_video | self_replay | self_dynamic | self_search
    item_key: str     # BV... 或 dyn_...
    title: str
    url: str
    author: str
    bvid: str = ""
    desc: str = ""
    pubdate: int = 0
    tag: str = "B站"
    author_uid: str = ""
    source_account_role: str = ""  # character_self | replay_account | third_party

    @property
    def published_at(self) -> str:
        if not self.pubdate:
            return ""
        try:
            return datetime.fromtimestamp(self.pubdate, tz=timezone.utc).isoformat()
        except Exception:
            return ""


class BilibiliAdapter:
    """轻量级 B 站适配器：WBI 签名 + Cookie 鉴权 + L1/L2/L3 三级内容提炼漏斗。"""

    def __init__(self, cookie: str = "", timeout_seconds: float = 15.0):
        self.cookie = normalize_bilibili_cookie(cookie)
        self.timeout_seconds = timeout_seconds
        self._wbi_keys: tuple[str, str] | None = None
        self._wbi_fetched_at: float = 0.0

    def update_cookie(self, cookie: str) -> None:
        normalized = normalize_bilibili_cookie(cookie)
        if normalized != self.cookie:
            self.cookie = normalized
            self._wbi_keys = None
            self._wbi_fetched_at = 0.0

    def _headers(self, referer: str = "https://www.bilibili.com/") -> dict[str, str]:
        headers = {
            "User-Agent": _DEFAULT_UA,
            "Referer": referer,
            "Origin": "https://www.bilibili.com",
            "Accept": "application/json, text/plain, */*",
        }
        if self.cookie:
            headers["Cookie"] = self.cookie
        return headers

    async def _get_json(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        use_wbi: bool = False,
        referer: str = "https://www.bilibili.com/",
    ) -> dict[str, Any]:
        req_params = dict(params or {})
        if use_wbi:
            img_key, sub_key = await self._ensure_wbi_keys()
            if img_key and sub_key:
                req_params = sign_wbi_params(req_params, img_key, sub_key)

        async with httpx.AsyncClient(timeout=self.timeout_seconds, follow_redirects=True) as client:
            resp = await client.get(url, params=req_params, headers=self._headers(referer))
            resp.raise_for_status()
            return resp.json()

    async def _ensure_wbi_keys(self) -> tuple[str, str]:
        now = time.monotonic()
        if self._wbi_keys and (now - self._wbi_fetched_at) < 43200:
            return self._wbi_keys
        try:
            data = await self._get_json("https://api.bilibili.com/x/web-interface/nav", use_wbi=False)
            wbi_img = (data.get("data") or {}).get("wbi_img") or {}
            img_url = str(wbi_img.get("img_url") or "")
            sub_url = str(wbi_img.get("sub_url") or "")
            img_key = img_url.rsplit("/", 1)[-1].split(".")[0] if img_url else ""
            sub_key = sub_url.rsplit("/", 1)[-1].split(".")[0] if sub_url else ""
            if img_key and sub_key:
                self._wbi_keys = (img_key, sub_key)
                self._wbi_fetched_at = now
                return self._wbi_keys
        except Exception as exc:
            logger.warning("Failed to fetch Bilibili WBI keys: %s", exc)
        return ("", "")

    async def test_connection(self) -> dict[str, Any]:
        """测试当前 B 站 Cookie 连通性与登录状态。"""
        try:
            data = await self._get_json("https://api.bilibili.com/x/web-interface/nav", use_wbi=False)
            d = data.get("data") or {}
            is_login = bool(d.get("isLogin"))
            return {
                "ok": True,
                "is_login": is_login,
                "uname": str(d.get("uname") or ""),
                "mid": str(d.get("mid") or ""),
                "message": f"已登录：{d.get('uname')}" if is_login else "可访问 B 站接口，但当前未登录（建议粘贴有效 Cookie 以避免风控）",
            }
        except Exception as exc:
            return {
                "ok": False,
                "is_login": False,
                "uname": "",
                "mid": "",
                "message": f"连接 B 站失败：{exc}",
            }

    async def fetch_user_videos(self, uid: str, limit: int = 5) -> list[BiliCandidate]:
        if not uid:
            return []
        try:
            data = await self._get_json(
                "https://api.bilibili.com/x/space/wbi/arc/search",
                params={"mid": uid, "pn": 1, "ps": limit, "order": "pubdate"},
                use_wbi=True,
                referer=f"https://space.bilibili.com/{uid}/video",
            )
            if data.get("code") != 0:
                logger.warning("Bilibili arc/search error for uid=%s: %s", uid, data.get("message"))
                return []
            vlist = ((data.get("data") or {}).get("list") or {}).get("vlist") or []
            results: list[BiliCandidate] = []
            for v in vlist[:limit]:
                bvid = str(v.get("bvid") or "").strip()
                if not bvid:
                    continue
                title = str(v.get("title") or "").strip()
                is_replay = any(k in title for k in ("回放", "录播", "直播"))
                results.append(
                    BiliCandidate(
                        source_type="self_replay" if is_replay else "self_video",
                        item_key=bvid,
                        bvid=bvid,
                        title=title,
                        url=f"https://www.bilibili.com/video/{bvid}",
                        author=str(v.get("author") or ""),
                        author_uid=str(v.get("mid") or uid),
                        desc=str(v.get("description") or ""),
                        pubdate=int(v.get("created") or 0),
                        tag="B站回放" if is_replay else "B站投稿",
                    )
                )
            return results
        except Exception as exc:
            logger.warning("fetch_user_videos failed for uid=%s: %s", uid, exc)
            return []

    async def fetch_user_replay_collections(self, uid: str, limit: int = 3) -> list[BiliCandidate]:
        """同时扫描主号合集(seasons)与系列(series)，优先匹配「回放/录播」并按 pubdate 倒序取最新视频。"""
        if not uid:
            return []
        try:
            data = await self._get_json(
                "https://api.bilibili.com/x/polymer/web-space/seasons_series_list",
                params={"mid": uid, "page_num": 1, "page_size": 20},
                use_wbi=False,
                referer=f"https://space.bilibili.com/{uid}/channel/collectiondetail",
            )
            if data.get("code") != 0:
                return []
            items_lists = (data.get("data") or {}).get("items_lists") or {}
            all_collections = list(items_lists.get("seasons_list") or []) + list(
                items_lists.get("series_list") or []
            )

            primary: list[BiliCandidate] = []
            fallback: list[BiliCandidate] = []

            for col in all_collections:
                meta = col.get("meta") or {}
                sname = str(meta.get("name") or "")
                is_primary = any(k in sname for k in ("回放", "录播"))
                is_fallback = (not is_primary) and ("直播" in sname)
                if not is_primary and not is_fallback:
                    continue
                target_bucket = primary if is_primary else fallback
                for arc in (col.get("archives") or [])[: max(limit, 5)]:
                    bvid = str(arc.get("bvid") or "").strip()
                    if not bvid:
                        continue
                    target_bucket.append(
                        BiliCandidate(
                            source_type="self_replay",
                            item_key=bvid,
                            bvid=bvid,
                            title=str(arc.get("title") or "").strip(),
                            url=f"https://www.bilibili.com/video/{bvid}",
                            author="",
                            author_uid=str(uid),
                            pubdate=int(arc.get("pubdate") or 0),
                            tag="直播回放",
                        )
                    )

            pool = primary if primary else fallback
            # 按发布时间倒序去重取最新
            dedup: dict[str, BiliCandidate] = {}
            for cand in sorted(pool, key=lambda x: x.pubdate, reverse=True):
                if cand.item_key not in dedup:
                    dedup[cand.item_key] = cand
            return list(dedup.values())[:limit]
        except Exception as exc:
            logger.warning("fetch_user_replay_collections failed for uid=%s: %s", uid, exc)
            return []

    async def fetch_user_dynamics(self, uid: str, limit: int = 3) -> list[BiliCandidate]:
        if not uid:
            return []
        try:
            data = await self._get_json(
                "https://api.bilibili.com/x/polymer/web-dynamic/v1/feed/space",
                params={"host_mid": uid, "timezone_offset": -480},
                use_wbi=False,
                referer=f"https://space.bilibili.com/{uid}/dynamic",
            )
            if data.get("code") != 0:
                logger.warning("Bilibili dynamics error for uid=%s: %s", uid, data.get("message"))
                return []
            items = (data.get("data") or {}).get("items") or []
            results: list[BiliCandidate] = []
            for item in items:
                dyn_id = str(item.get("id_str") or "").strip()
                if not dyn_id:
                    continue
                modules = item.get("modules") or {}
                author_name = str((modules.get("module_author") or {}).get("name") or "")
                pub_ts = int((modules.get("module_author") or {}).get("pub_ts") or 0)
                dyn_mod = modules.get("module_dynamic") or {}
                desc_text = str((dyn_mod.get("desc") or {}).get("text") or "").strip()
                major = dyn_mod.get("major") or {}
                archive = major.get("archive") or {}
                opus = major.get("opus") or {}
                opus_text = str(((opus.get("summary") or {}).get("text")) or "").strip()
                opus_title = str(opus.get("title") or "").strip()

                text = desc_text or opus_text or str(archive.get("title") or "").strip()
                if not text:
                    continue
                title = opus_title or (text[:40] + ("…" if len(text) > 40 else ""))
                results.append(
                    BiliCandidate(
                        source_type="self_dynamic",
                        item_key=f"dyn_{dyn_id}",
                        title=title,
                        url=f"https://t.bilibili.com/{dyn_id}",
                        author=author_name,
                        author_uid=str((modules.get("module_author") or {}).get("mid") or uid),
                        desc=text[:500],
                        pubdate=pub_ts,
                        tag="B站动态",
                    )
                )
                if len(results) >= limit:
                    break
            return results
        except Exception as exc:
            logger.warning("fetch_user_dynamics failed for uid=%s: %s", uid, exc)
            return []

    async def search_videos(self, keyword: str, limit: int = 5) -> list[BiliCandidate]:
        if not keyword.strip():
            return []
        try:
            data = await self._get_json(
                "https://api.bilibili.com/x/web-interface/wbi/search/type",
                params={
                    "search_type": "video",
                    "keyword": keyword.strip(),
                    "order": "pubdate",
                    "page": 1,
                    "page_size": limit,
                },
                use_wbi=True,
                referer=f"https://search.bilibili.com/all?keyword={urllib.parse.quote(keyword.strip())}",
            )
            if data.get("code") != 0:
                logger.warning("Bilibili search error for kw=%s: %s", keyword, data.get("message"))
                return []
            items = (data.get("data") or {}).get("result") or []
            results: list[BiliCandidate] = []
            for v in items[:limit]:
                bvid = str(v.get("bvid") or "").strip()
                if not bvid:
                    continue
                raw_title = str(v.get("title") or "")
                title = _HTML_TAG_RE.sub("", raw_title).strip()
                results.append(
                    BiliCandidate(
                        source_type="self_search",
                        item_key=bvid,
                        bvid=bvid,
                        title=title,
                        url=f"https://www.bilibili.com/video/{bvid}",
                        author=str(v.get("author") or ""),
                        author_uid=str(v.get("mid") or ""),
                        desc=str(v.get("description") or ""),
                        pubdate=int(v.get("pubdate") or 0),
                        tag="B站切片",
                    )
                )
            return results
        except Exception as exc:
            logger.warning("search_videos failed for kw=%s: %s", keyword, exc)
            return []

    async def extract_video_context(self, bvid: str) -> dict[str, Any]:
        """三级轻量化内容提炼漏斗：L1 官方AI总结 → L2 官方字幕抽样 → L3 标题简介+独立热门评论。"""
        info: dict[str, Any] = {
            "bvid": bvid,
            "title": "",
            "author": "",
            "author_uid": "",
            "tname": "",
            "desc": "",
            "level": "L3",
            "evidence_level": "metadata",
            "content": "",
            "comments": [],
        }
        try:
            view_resp = await self._get_json(
                "https://api.bilibili.com/x/web-interface/view",
                params={"bvid": bvid},
                use_wbi=False,
                referer=f"https://www.bilibili.com/video/{bvid}",
            )
            if view_resp.get("code") != 0:
                return info
            vdata = view_resp.get("data") or {}
            aid = vdata.get("aid")
            cid = vdata.get("cid")
            owner = vdata.get("owner") or {}
            up_mid = owner.get("mid")
            info["title"] = str(vdata.get("title") or "").strip()
            info["author"] = str(owner.get("name") or "").strip()
            info["author_uid"] = str(up_mid or "")
            info["tname"] = str(vdata.get("tname") or "").strip()
            info["desc"] = str(vdata.get("desc") or "").strip()

            # L1: B 站官方 AI 课代表总结
            if cid and up_mid:
                l1 = await self._fetch_ai_conclusion(bvid, cid, up_mid)
                if l1:
                    info["level"] = "L1"
                    info["evidence_level"] = "official_summary"
                    info["content"] = l1
                    return info

            # L2: 官方 CC / AI 自动字幕
            if cid:
                l2 = await self._fetch_subtitle_text(bvid, cid)
                if l2:
                    info["level"] = "L2"
                    info["evidence_level"] = "subtitle"
                    info["content"] = sample_long_text(l2, max_chars=2000)
                    return info

            # L3: 标题 + 简介 + 独立热门前 5 条评论（明确分离评论，避免混为本人原话）
            comments = await self._fetch_top_comments(aid, bvid) if aid else []
            parts = [f"标题：{info['title']}"]
            if info["tname"]:
                parts.append(f"分区：{info['tname']}")
            if info["desc"]:
                parts.append(f"简介：{info['desc'][:300]}")
            info["level"] = "L3"
            info["evidence_level"] = "metadata"
            info["content"] = "\n".join(parts)
            info["comments"] = comments
            return info
        except Exception as exc:
            logger.warning("extract_video_context failed for %s: %s", bvid, exc)
            return info

    async def _fetch_ai_conclusion(self, bvid: str, cid: int, up_mid: int) -> str:
        try:
            resp = await self._get_json(
                "https://api.bilibili.com/x/web-interface/view/conclusion/get",
                params={"bvid": bvid, "cid": cid, "up_mid": up_mid},
                use_wbi=True,
                referer=f"https://www.bilibili.com/video/{bvid}",
            )
            if resp.get("code") != 0:
                return ""
            model_res = (resp.get("data") or {}).get("model_result") or {}
            summary = str(model_res.get("summary") or "").strip()
            outline = model_res.get("outline") or []
            lines: list[str] = []
            if summary:
                lines.append(f"AI总结：{summary}")
            for sec in outline[:8]:
                sec_title = str(sec.get("title") or "").strip()
                if sec_title:
                    lines.append(f"- {sec_title}")
                for part in (sec.get("part_outline") or [])[:3]:
                    p_content = str(part.get("content") or "").strip()
                    if p_content:
                        lines.append(f"  · {p_content}")
            return "\n".join(lines).strip()
        except Exception:
            return ""

    async def _fetch_subtitle_text(self, bvid: str, cid: int) -> str:
        try:
            resp = await self._get_json(
                "https://api.bilibili.com/x/player/wbi/v2",
                params={"bvid": bvid, "cid": cid},
                use_wbi=True,
                referer=f"https://www.bilibili.com/video/{bvid}",
            )
            if resp.get("code") != 0:
                return ""
            subtitles = ((resp.get("data") or {}).get("subtitle") or {}).get("subtitles") or []
            if not subtitles:
                return ""
            sub_url = str(subtitles[0].get("subtitle_url") or "").strip()
            if not sub_url:
                return ""
            if sub_url.startswith("//"):
                sub_url = "https:" + sub_url
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                sresp = await client.get(sub_url, headers=self._headers(f"https://www.bilibili.com/video/{bvid}"))
                sresp.raise_for_status()
                body = sresp.json().get("body") or []
            return " ".join(str(line.get("content") or "").strip() for line in body if line.get("content"))
        except Exception:
            return ""

    async def _fetch_top_comments(self, aid: int, bvid: str, limit: int = 5) -> list[str]:
        try:
            resp = await self._get_json(
                "https://api.bilibili.com/x/v2/reply",
                params={"type": 1, "oid": aid, "sort": 2, "ps": limit},
                use_wbi=False,
                referer=f"https://www.bilibili.com/video/{bvid}",
            )
            if resp.get("code") != 0:
                return []
            replies = (resp.get("data") or {}).get("replies") or []
            out: list[str] = []
            for r in replies[:limit]:
                msg = str(((r.get("content") or {}).get("message")) or "").strip()
                if msg:
                    out.append(msg[:120])
            return out
        except Exception:
            return []
