import json
from pydantic import BaseModel, Field, model_validator
from backend.config import Settings
from backend.db.repository import Repository

RUNTIME_SETTINGS_KEY = "runtime_global_settings"


def mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "*" * len(s)
    return f"{s[:4]}{'*' * min(12, len(s) - 8)}{s[-4:]}"


class GlobalSettings(BaseModel):
    # LLM
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    llm_temperature: float = Field(default=0.85, ge=0.0, le=2.0)

    # TTS
    tts_enabled: bool = True
    tts_base_url: str = "http://127.0.0.1:9880"
    tts_timeout_seconds: float = Field(default=45.0, ge=5.0, le=300.0)

    # 推送通知
    notify_webhook_url: str = ""
    app_public_url: str = ""

    # 后台生活引擎与防打扰
    life_engine_enabled: bool = True
    life_interval_min_minutes: int = Field(default=90, ge=5, le=1440)
    life_interval_max_minutes: int = Field(default=210, ge=5, le=1440)
    quiet_hours_start: int = Field(default=1, ge=0, le=23)
    quiet_hours_end: int = Field(default=8, ge=0, le=23)
    proactive_cooldown_minutes: int = Field(default=240, ge=0, le=2880)
    recent_chat_cooldown_minutes: int = Field(default=60, ge=0, le=1440)

    @model_validator(mode="after")
    def _validate_interval(self) -> "GlobalSettings":
        if self.life_interval_max_minutes < self.life_interval_min_minutes:
            self.life_interval_max_minutes = self.life_interval_min_minutes
        return self

    @classmethod
    def from_env_settings(cls, cfg: Settings) -> "GlobalSettings":
        return cls(
            llm_base_url=cfg.llm_base_url,
            llm_api_key=cfg.llm_api_key,
            llm_model=cfg.llm_model,
            llm_temperature=cfg.llm_temperature,
            tts_enabled=cfg.tts_enabled,
            tts_base_url=cfg.tts_base_url,
            tts_timeout_seconds=cfg.tts_timeout_seconds,
            notify_webhook_url=cfg.notify_webhook_url,
            app_public_url=cfg.app_public_url,
            life_engine_enabled=cfg.life_engine_enabled,
            life_interval_min_minutes=cfg.life_interval_min_minutes,
            life_interval_max_minutes=cfg.life_interval_max_minutes,
            quiet_hours_start=cfg.quiet_hours_start,
            quiet_hours_end=cfg.quiet_hours_end,
            proactive_cooldown_minutes=cfg.proactive_cooldown_minutes,
            recent_chat_cooldown_minutes=cfg.recent_chat_cooldown_minutes,
        )


class GlobalSettingsUpdate(BaseModel):
    llm_base_url: str
    llm_api_key: str | None = None  # 传空或 None 表示保留原 API Key
    llm_model: str
    llm_temperature: float = Field(ge=0.0, le=2.0)

    tts_enabled: bool
    tts_base_url: str
    tts_timeout_seconds: float = Field(ge=5.0, le=300.0)

    notify_webhook_url: str = ""
    app_public_url: str = ""

    life_engine_enabled: bool
    life_interval_min_minutes: int = Field(ge=5, le=1440)
    life_interval_max_minutes: int = Field(ge=5, le=1440)
    quiet_hours_start: int = Field(ge=0, le=23)
    quiet_hours_end: int = Field(ge=0, le=23)
    proactive_cooldown_minutes: int = Field(ge=0, le=2880)
    recent_chat_cooldown_minutes: int = Field(ge=0, le=1440)


class GlobalSettingsOut(BaseModel):
    llm_base_url: str
    has_api_key: bool
    llm_api_key_masked: str
    llm_model: str
    llm_temperature: float

    tts_enabled: bool
    tts_base_url: str
    tts_timeout_seconds: float

    notify_webhook_url: str
    app_public_url: str

    life_engine_enabled: bool
    life_interval_min_minutes: int
    life_interval_max_minutes: int
    quiet_hours_start: int
    quiet_hours_end: int
    proactive_cooldown_minutes: int
    recent_chat_cooldown_minutes: int
    next_life_runs: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def from_settings(
        cls,
        g: GlobalSettings,
        next_life_runs: dict[str, str] | None = None,
    ) -> "GlobalSettingsOut":
        return cls(
            llm_base_url=g.llm_base_url,
            has_api_key=bool(g.llm_api_key.strip()),
            llm_api_key_masked=mask_secret(g.llm_api_key),
            llm_model=g.llm_model,
            llm_temperature=g.llm_temperature,
            tts_enabled=g.tts_enabled,
            tts_base_url=g.tts_base_url,
            tts_timeout_seconds=g.tts_timeout_seconds,
            notify_webhook_url=g.notify_webhook_url,
            app_public_url=g.app_public_url,
            life_engine_enabled=g.life_engine_enabled,
            life_interval_min_minutes=g.life_interval_min_minutes,
            life_interval_max_minutes=g.life_interval_max_minutes,
            quiet_hours_start=g.quiet_hours_start,
            quiet_hours_end=g.quiet_hours_end,
            proactive_cooldown_minutes=g.proactive_cooldown_minutes,
            recent_chat_cooldown_minutes=g.recent_chat_cooldown_minutes,
            next_life_runs=next_life_runs or {},
        )


async def load_global_settings(repo: Repository, env_cfg: Settings) -> GlobalSettings:
    base = GlobalSettings.from_env_settings(env_cfg).model_dump()
    raw = await repo.get_state(RUNTIME_SETTINGS_KEY)
    if raw:
        try:
            overrides = json.loads(raw)
            if isinstance(overrides, dict):
                base.update(overrides)
        except Exception:
            pass
    # 同步历史 tts_enabled KV（如果独立切换过顶部按钮）
    tts_kv = await repo.get_state("tts_enabled")
    if tts_kv is not None:
        base["tts_enabled"] = tts_kv.lower() == "true"
    return GlobalSettings.model_validate(base)


async def save_global_settings(
    repo: Repository,
    current: GlobalSettings,
    update: GlobalSettingsUpdate,
) -> GlobalSettings:
    data = update.model_dump()
    if not (data.get("llm_api_key") or "").strip():
        data["llm_api_key"] = current.llm_api_key
    else:
        data["llm_api_key"] = data["llm_api_key"].strip()

    merged = GlobalSettings.model_validate(data)
    await repo.set_state(RUNTIME_SETTINGS_KEY, merged.model_dump_json())
    await repo.set_state("tts_enabled", "true" if merged.tts_enabled else "false")
    return merged
