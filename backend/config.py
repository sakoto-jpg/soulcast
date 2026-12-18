from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_host: str = "0.0.0.0"
    app_port: int = 8000
    default_character_id: str = "tiandou"
    data_dir: Path = Path("./data")
    characters_dir: Path = Path("./characters")

    # LLM
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    llm_temperature: float = 0.85

    # GPT-SoVITS v2Pro
    tts_enabled: bool = True
    tts_base_url: str = "http://127.0.0.1:9880"
    tts_timeout_seconds: float = 45.0

    # 企业微信 Webhook / Apprise 推送
    notify_webhook_url: str = ""
    app_public_url: str = ""

    # 后台生活引擎
    life_engine_enabled: bool = True
    life_engine_interval_minutes: int = 150
    life_interval_min_minutes: int = 90
    life_interval_max_minutes: int = 210
    quiet_hours_start: int = 1
    quiet_hours_end: int = 8
    proactive_cooldown_minutes: int = 240
    recent_chat_cooldown_minutes: int = 60

    # 自主冲浪引擎 (B站)
    bilibili_cookie: str = ""
    surf_engine_enabled: bool = True
    surf_interval_min_minutes: int = 180
    surf_interval_max_minutes: int = 360

    @property
    def db_path(self) -> Path:
        return self.data_dir / "soulcast.db"

    @property
    def audio_dir(self) -> Path:
        return self.data_dir / "audio"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.characters_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
