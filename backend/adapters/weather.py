import logging
import time
import httpx
from backend.schemas.character import LocationConfig

logger = logging.getLogger(__name__)

WMO_CODE_ZH: dict[int, str] = {
    0: "晴",
    1: "大部晴朗",
    2: "多云",
    3: "阴",
    45: "有雾",
    48: "冻雾",
    51: "毛毛雨",
    53: "小雨",
    55: "细雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "阵雨",
    81: "中阵雨",
    82: "强阵雨",
    85: "阵雪",
    86: "强阵雪",
    95: "雷阵雨",
    96: "雷阵雨伴冰雹",
    99: "强雷暴",
}


class WeatherAdapter:
    """基于 Open-Meteo（免费免 Key）获取实时天气，内置 30 分钟内存缓存。"""

    def __init__(self, cache_ttl_seconds: int = 1800):
        self.cache_ttl_seconds = cache_ttl_seconds
        self._cache: dict[str, tuple[float, str]] = {}

    async def get_summary(self, location: LocationConfig) -> str:
        cache_key = f"{location.latitude:.3f},{location.longitude:.3f}"
        now = time.monotonic()
        cached = self._cache.get(cache_key)
        if cached and now - cached[0] < self.cache_ttl_seconds:
            return cached[1]

        url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": location.latitude,
            "longitude": location.longitude,
            "current": "temperature_2m,apparent_temperature,weather_code",
            "timezone": "auto",
        }
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
            current = data.get("current") or {}
            temp = current.get("temperature_2m")
            code = current.get("weather_code")
            desc = WMO_CODE_ZH.get(code, "天气平稳") if isinstance(code, int) else "天气平稳"
            summary = f"{location.city} {desc} {round(temp)}°C" if temp is not None else f"{location.city} {desc}"
            self._cache[cache_key] = (now, summary)
            return summary
        except Exception as exc:
            logger.warning("Weather fetch failed (non-fatal): %s", exc)
            return cached[1] if cached else ""
