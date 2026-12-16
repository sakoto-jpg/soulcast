import asyncio
from collections.abc import AsyncIterator
import logging
import re
from pathlib import Path
import httpx
from backend.schemas.character import TTSConfig

logger = logging.getLogger(__name__)

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_BRACKET_ACTION_RE = re.compile(r"[*＊].*?[*＊]")


def clean_text_for_tts(text: str) -> str:
    """清洗不适合语音朗读的 URL、舞台动作符号与多余空白。"""
    cleaned = _URL_RE.sub("", text)
    cleaned = _BRACKET_ACTION_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    # 过滤掉仅包含标点或空白的无效片段
    if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", cleaned):
        return ""
    return cleaned


class GPTSoVITSAdapter:
    """对接 GPT-SoVITS v2Pro (api_v2.py POST /tts) 的异步适配器。"""

    def __init__(self, base_url: str, audio_dir: Path, timeout_seconds: float = 45.0):
        self.base_url = base_url.rstrip("/")
        self.audio_dir = audio_dir
        self.timeout_seconds = timeout_seconds
        self._stream_locks: dict[int, asyncio.Lock] = {}

    def get_cached_path(self, message_id: int, ext: str = "mp3") -> Path:
        return self.audio_dir / f"msg_{message_id}.{ext.lstrip('.')}"

    async def stream_and_cache(
        self,
        message_id: int,
        text: str,
        tts_cfg: TTSConfig,
        emotion: str = "",
    ) -> AsyncIterator[bytes]:
        """AllTalk 模式下边从 10201 流式读取 MP3 chunk 边 yield 给前端，同时落盘缓存。"""
        cleaned = clean_text_for_tts(text)
        if not cleaned or not tts_cfg.is_configured():
            return

        ext = "mp3"
        final_path = self.get_cached_path(message_id, ext)
        lock = self._stream_locks.setdefault(message_id, asyncio.Lock())

        async with lock:
            if final_path.exists() and final_path.stat().st_size > 0:
                data = final_path.read_bytes()
                for offset in range(0, len(data), 16384):
                    yield data[offset : offset + 16384]
                return

            url = f"{self.base_url}/api/tts-generate-streaming"
            params = {
                "text": cleaned,
                "voice": tts_cfg.voice,
                "language": tts_cfg.text_lang or "zh",
            }
            if emotion:
                params["emotion"] = emotion

            self.audio_dir.mkdir(parents=True, exist_ok=True)
            part_path = self.audio_dir / f"msg_{message_id}.{ext}.part"
            total_written = 0
            try:
                with part_path.open("wb") as f:
                    async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                        async with client.stream("GET", url, params=params) as resp:
                            resp.raise_for_status()
                            async for chunk in resp.aiter_bytes(chunk_size=4096):
                                if not chunk:
                                    continue
                                f.write(chunk)
                                total_written += len(chunk)
                                yield chunk
                if total_written > 0:
                    part_path.replace(final_path)
                else:
                    part_path.unlink(missing_ok=True)
            except Exception:
                part_path.unlink(missing_ok=True)
                raise

    async def synthesize(
        self,
        message_id: int,
        text: str,
        tts_cfg: TTSConfig,
        emotion: str = "",
    ) -> str | None:
        if not tts_cfg.is_configured():
            logger.debug("TTS skipped: tts config not ready (mode=%s).", tts_cfg.mode)
            return None

        cleaned = clean_text_for_tts(text)
        if not cleaned:
            return None

        if tts_cfg.mode == "alltalk":
            url = f"{self.base_url}/api/tts-generate-streaming"
            params = {
                "text": cleaned,
                "voice": tts_cfg.voice,
                "language": tts_cfg.text_lang or "zh",
            }
            if emotion:
                params["emotion"] = emotion
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                audio_bytes = resp.content
            ext = "mp3"
        else:
            payload = {
                "text": cleaned,
                "text_lang": tts_cfg.text_lang,
                "ref_audio_path": tts_cfg.ref_audio_path,
                "prompt_text": tts_cfg.prompt_text,
                "prompt_lang": tts_cfg.prompt_lang,
                "media_type": tts_cfg.media_type,
                **tts_cfg.extra_params,
            }
            url = f"{self.base_url}/tts"
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                audio_bytes = resp.content
            ext = tts_cfg.media_type.lower().lstrip(".") or "wav"

        filename = f"msg_{message_id}.{ext}"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.audio_dir / filename
        out_path.write_bytes(audio_bytes)
        return filename
