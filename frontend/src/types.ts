export interface LinkCardData {
  title: string
  url: string
  author: string
  tag: string
}

export interface MessageItem {
  id: number
  character_id: string
  role: 'user' | 'assistant'
  content: string
  group_id: string
  source: 'chat' | 'proactive_life' | 'proactive_surf'
  emotion?: string
  link_card?: LinkCardData | null
  audio_url: string | null
  audio_status: 'none' | 'pending' | 'ready' | 'failed'
  created_at: string
}

export interface SurfItemData {
  id: number
  character_id: string
  source_type: 'self_video' | 'self_replay' | 'self_dynamic' | 'self_search'
  item_key: string
  title: string
  url: string
  author: string
  summary: string
  shared: boolean
  created_at: string
}

export interface LifeLogItem {
  id: number
  character_id: string
  log_date: string
  time_label: string
  mood: string
  activity: string
  content: string
  weather_snapshot: string
  created_at: string
}

export type MemoryScope = 'self' | 'user' | 'shared' | 'external_perception' | 'unknown'
export type MemoryType = 'episode' | 'fact' | 'preference' | 'relationship' | 'observation' | 'daily_summary'
export type MemoryStatus = 'active' | 'superseded' | 'disputed' | 'archived' | 'deleted'
export type EvidenceLevel =
  | 'direct_statement'
  | 'subtitle'
  | 'official_summary'
  | 'metadata'
  | 'audience_comment'
  | 'inference'

export interface MemorySourceItem {
  id: number
  memory_id: number
  character_id: string
  source_type: string
  source_ref: string
  evidence_level: EvidenceLevel
  observed_at: string
  snippet: string
  metadata: Record<string, any>
  created_at: string
}

export interface MemoryItem {
  id: number
  character_id: string
  scope: MemoryScope
  mem_type: MemoryType
  content: string
  event_at: string
  valid_from: string
  valid_to: string
  observed_at: string
  source_type: string
  source_ref: string
  attribution: string
  evidence_level: EvidenceLevel
  confidence: number
  importance: number
  status: MemoryStatus
  supersedes_id: number | null
  source_count: number
  metadata: Record<string, any>
  created_at: string
  updated_at: string
}

export interface CharacterSummary {
  id: string
  name: string
  avatar: string
  tts_configured: boolean
  last_message?: string
  last_message_at?: string
  activity?: string
  mood?: string
}

export interface CharacterStatus {
  id: string
  name: string
  avatar: string
  city: string
  weather: string
  activity: string
  mood: string
  tts_enabled: boolean
  tts_configured: boolean
  corrections_count: number
}

export interface UserScheduleData {
  wake_time: string
  breakfast_range: string
  lunch_range: string
  dinner_range: string
  sleep_time: string
  custom_notes: string
}

export interface GlobalSettingsData {
  llm_base_url: string
  has_api_key: boolean
  llm_api_key_masked: string
  llm_model: string
  llm_temperature: number
  tts_enabled: boolean
  tts_base_url: string
  tts_timeout_seconds: number
  notify_webhook_url: string
  app_public_url: string
  life_engine_enabled: boolean
  life_interval_min_minutes: number
  life_interval_max_minutes: number
  quiet_hours_start: number
  quiet_hours_end: number
  proactive_cooldown_minutes: number
  recent_chat_cooldown_minutes: number
  user_schedule: UserScheduleData
  has_bilibili_cookie: boolean
  bilibili_cookie_masked: string
  surf_engine_enabled: boolean
  surf_interval_min_minutes: number
  surf_interval_max_minutes: number
  next_life_runs: Record<string, string>
  next_surf_runs: Record<string, string>
}

export interface CharacterConfigPayload {
  config: {
    meta: {
      id: string
      name: string
      avatar: string
      timezone: string
      location: {
        city: string
        latitude: number
        longitude: number
      }
    }
    persona: {
      core_identity: string
      daily_routine: string
    }
    emotional_dynamics: {
      relationship: string
      user_nickname: string
    }
    tts: {
      enabled: boolean
      mode: string
      voice: string
      ref_audio_path: string
      prompt_text: string
      prompt_lang: string
      text_lang: string
      media_type: string
      emotions: Record<string, string>
      extra_params: Record<string, any>
    }
    surfing_interests: {
      enabled: boolean
      bilibili_uid: string
      replay_uids: string[]
      self_search_keywords: string[]
      like: string[]
      dislike: string[]
      share_style: string
    }
    corrections: string[]
  }
  raw_yaml: string
}

export interface WSEvent {
  type: 'message' | 'typing' | 'audio_pending' | 'audio_ready' | 'audio_failed' | 'life_log' | 'surf_item' | 'tts_toggled' | 'error' | 'pong'
  data?: any
}
