export interface MessageItem {
  id: number
  character_id: string
  role: 'user' | 'assistant'
  content: string
  group_id: string
  source: 'chat' | 'proactive_life' | 'proactive_surf'
  emotion?: string
  audio_url: string | null
  audio_status: 'none' | 'pending' | 'ready' | 'failed'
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

export interface CharacterSummary {
  id: string
  name: string
  avatar: string
  tts_configured: boolean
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

export interface WSEvent {
  type: 'message' | 'typing' | 'audio_pending' | 'audio_ready' | 'audio_failed' | 'life_log' | 'tts_toggled' | 'error' | 'pong'
  data?: any
}
