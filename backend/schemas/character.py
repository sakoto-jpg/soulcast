from typing import Any
from pydantic import BaseModel, Field


class LocationConfig(BaseModel):
    city: str = "乌鲁木齐"
    latitude: float = 43.8256
    longitude: float = 87.6168


class CharacterMeta(BaseModel):
    id: str
    name: str
    avatar: str = ""
    timezone: str = "Asia/Shanghai"
    location: LocationConfig = Field(default_factory=LocationConfig)


class SpeechStyle(BaseModel):
    tone: str = ""
    catchphrases: list[str] = Field(default_factory=list)
    punctuation_habits: str = ""


class PersonaConfig(BaseModel):
    core_identity: str = ""
    behavior_rules: list[str] = Field(default_factory=list)
    speech_style: SpeechStyle = Field(default_factory=SpeechStyle)
    daily_routine: str = ""


class EmotionalTriggers(BaseModel):
    excited: list[str] = Field(default_factory=list)
    annoyed_or_defensive: list[str] = Field(default_factory=list)
    lazy_or_dismissive: list[str] = Field(default_factory=list)


class EmotionalDynamics(BaseModel):
    relationship: str = ""
    user_nickname: str = "你"
    triggers: EmotionalTriggers = Field(default_factory=EmotionalTriggers)
    cooldown_and_recovery: str = ""


class SurfingInterests(BaseModel):
    enabled: bool = True
    bilibili_uid: str = ""
    replay_uids: list[str] = Field(default_factory=list)
    self_search_keywords: list[str] = Field(default_factory=list)
    like: list[str] = Field(default_factory=list)
    dislike: list[str] = Field(default_factory=list)
    share_style: str = ""


class FewShotExample(BaseModel):
    scene: str = ""
    user: str
    assistant: str


class TTSConfig(BaseModel):
    enabled: bool = True
    mode: str = "gptsovits"  # "alltalk" (情绪路由 10201) | "gptsovits" (裸 api_v2 9880)
    voice: str = ""
    ref_audio_path: str = ""
    prompt_text: str = ""
    prompt_lang: str = "zh"
    text_lang: str = "zh"
    media_type: str = "wav"
    emotions: dict[str, str] = Field(default_factory=dict)
    extra_params: dict[str, Any] = Field(default_factory=dict)

    def is_configured(self) -> bool:
        if not self.enabled:
            return False
        if self.mode == "alltalk":
            return bool(self.voice)
        return bool(self.ref_audio_path)


class CharacterConfig(BaseModel):
    meta: CharacterMeta
    persona: PersonaConfig = Field(default_factory=PersonaConfig)
    emotional_dynamics: EmotionalDynamics = Field(default_factory=EmotionalDynamics)
    hard_rules: list[str] = Field(default_factory=list)
    surfing_interests: SurfingInterests = Field(default_factory=SurfingInterests)
    few_shot_examples: list[FewShotExample] = Field(default_factory=list)
    tts: TTSConfig = Field(default_factory=TTSConfig)
    corrections: list[str] = Field(default_factory=list)
