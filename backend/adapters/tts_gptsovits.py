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
