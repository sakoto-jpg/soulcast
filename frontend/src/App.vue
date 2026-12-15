<script setup lang="ts">
import { nextTick, onMounted, ref } from 'vue'
import ChatHeader from './components/ChatHeader.vue'
import InputBar from './components/InputBar.vue'
import LifeDrawer from './components/LifeDrawer.vue'
import MessageBubble from './components/MessageBubble.vue'
import SettingsModal from './components/SettingsModal.vue'
import { useAudioPlayer } from './composables/useAudioPlayer'
import { useWebSocket } from './composables/useWebSocket'
import type { CharacterStatus, CharacterSummary, LifeLogItem, MessageItem, WSEvent } from './types'

const STORAGE_CHAR_KEY = 'soulcast_active_character'

const { autoPlay, enqueueAutoPlay, toggleAutoPlay } = useAudioPlayer()

const characters = ref<CharacterSummary[]>([])
const activeCharacterId = ref<string>(localStorage.getItem(STORAGE_CHAR_KEY) || '')
const unreadIds = ref<string[]>([])
const status = ref<CharacterStatus | null>(null)
const messages = ref<MessageItem[]>([])
const lifeLogs = ref<LifeLogItem[]>([])
const typing = ref(false)
const drawerOpen = ref(false)
const settingsOpen = ref(false)
const triggeringLife = ref(false)
const errorBanner = ref('')
const listRef = ref<HTMLElement | null>(null)

function scrollToBottom(smooth = false) {
  nextTick(() => {
    if (!listRef.value) return
    listRef.value.scrollTo({
      top: listRef.value.scrollHeight,
      behavior: smooth ? 'smooth' : 'auto',
    })
  })
}

function upsertMessage(msg: MessageItem) {
  const idx = messages.value.findIndex((m) => m.id === msg.id)
  if (idx >= 0) {
    messages.value[idx] = msg
  } else {
    messages.value.push(msg)
    scrollToBottom(true)
  }
}

function formatDivider(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const now = new Date()
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  const sameDay =
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate()
  if (sameDay) return `${hh}:${mm}`
  return `${d.getMonth() + 1}月${d.getDate()}日 ${hh}:${mm}`
}

function getTimeDivider(index: number): string | null {
  const cur = messages.value[index]
  if (!cur) return null
  if (index === 0) return formatDivider(cur.created_at)
  const prev = messages.value[index - 1]
  const diffMs = new Date(cur.created_at).getTime() - new Date(prev.created_at).getTime()
  if (diffMs > 5 * 60 * 1000) {
    return formatDivider(cur.created_at)
  }
  return null
}

function handleWsEvent(event: WSEvent) {
  const currentId = activeCharacterId.value || status.value?.id || ''

  if (event.type === 'message' && event.data) {
    const msg = event.data as MessageItem
    if (!currentId || msg.character_id === currentId) {
      upsertMessage(msg)
    } else if (msg.role === 'assistant' && !unreadIds.value.includes(msg.character_id)) {
      unreadIds.value.push(msg.character_id)
    }
  } else if (
    (event.type === 'audio_ready' || event.type === 'audio_failed' || event.type === 'audio_pending') &&
    event.data
  ) {
    const updated = event.data as MessageItem
    if (!currentId || updated.character_id === currentId) {
      upsertMessage(updated)
      if (event.type === 'audio_ready' && updated.audio_status === 'ready' && updated.audio_url) {
        enqueueAutoPlay(updated.id, updated.audio_url)
      }
    }
  } else if (event.type === 'typing' && event.data) {
    if (!currentId || event.data.character_id === currentId) {
      typing.value = Boolean(event.data.typing)
      if (typing.value) scrollToBottom(true)
    }
  } else if (event.type === 'life_log' && event.data) {
    const log = event.data as LifeLogItem
    if (!currentId || log.character_id === currentId) {
      if (!lifeLogs.value.some((l) => l.id === log.id)) {
        lifeLogs.value.push(log)
      }
      if (status.value) {
        status.value.activity = log.activity
        status.value.mood = log.mood
        if (log.weather_snapshot) status.value.weather = log.weather_snapshot
      }
    }
  } else if (event.type === 'tts_toggled' && event.data && status.value) {
    status.value.tts_enabled = Boolean(event.data.enabled)
  } else if (event.type === 'error' && event.data?.message) {
    errorBanner.value = event.data.message
    window.setTimeout(() => {
      errorBanner.value = ''
    }, 6000)
  }
}

const { connected, sendMessage } = useWebSocket(handleWsEvent)

async function loadCharacterData(characterId?: string) {
  const qs = characterId ? `?character_id=${encodeURIComponent(characterId)}` : ''
  const msgQs = characterId
    ? `?character_id=${encodeURIComponent(characterId)}&limit=60`
    : '?limit=60'
  const [statusRes, msgRes, lifeRes] = await Promise.all([
    fetch(`/api/status${qs}`),
    fetch(`/api/messages${msgQs}`),
    fetch(`/api/life-logs${qs}`),
  ])
  if (statusRes.ok) {
    status.value = await statusRes.json()
    if (status.value?.id) {
      activeCharacterId.value = status.value.id
      localStorage.setItem(STORAGE_CHAR_KEY, status.value.id)
      unreadIds.value = unreadIds.value.filter((id) => id !== status.value?.id)
    }
  }
  if (msgRes.ok) messages.value = await msgRes.json()
  if (lifeRes.ok) lifeLogs.value = await lifeRes.json()
  typing.value = false
  scrollToBottom(false)
}

async function loadInitialData() {
  try {
    const charsRes = await fetch('/api/characters')
    if (charsRes.ok) {
      characters.value = await charsRes.json()
    }
    const saved = activeCharacterId.value
    const validSaved = saved && characters.value.some((c) => c.id === saved) ? saved : undefined
    await loadCharacterData(validSaved)
  } catch {
    errorBanner.value = '加载初始化数据失败，请检查后端服务是否运行'
  }
}

async function handleSelectCharacter(characterId: string) {
  if (characterId === activeCharacterId.value) return
  errorBanner.value = ''
  await loadCharacterData(characterId)
}

async function handleSettingsSaved() {
  const charsRes = await fetch('/api/characters')
  if (charsRes.ok) {
    characters.value = await charsRes.json()
  }
  await loadCharacterData(activeCharacterId.value || undefined)
}

async function handleSend(text: string) {
  errorBanner.value = ''
  const sentViaWs = sendMessage(text, status.value?.id)
  if (!sentViaWs) {
    // WebSocket 尚未就绪时降级走 HTTP
    try {
      const res = await fetch('/api/messages', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: text, character_id: status.value?.id }),
      })
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: '发送失败' }))
        errorBanner.value = err.detail || '发送失败'
      } else {
        await loadInitialData()
      }
    } catch {
      errorBanner.value = '网络异常，发送失败'
    }
  }
}

async function handleToggleTts() {
  if (!status.value) return
  const next = !status.value.tts_enabled
  const res = await fetch('/api/settings/tts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled: next }),
  })
  if (res.ok) {
    status.value.tts_enabled = next
  }
}

async function handleRetryTts(messageId: number) {
  await fetch(`/api/messages/${messageId}/retry-tts`, { method: 'POST' })
}

async function handleTriggerLife(forceProactive: boolean) {
  triggeringLife.value = true
  errorBanner.value = ''
  try {
    const res = await fetch('/api/life-logs/trigger', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        character_id: status.value?.id,
        allow_proactive: true,
        force_proactive: forceProactive,
      }),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: '触发失败' }))
      errorBanner.value = err.detail || '触发失败'
    }
  } finally {
    triggeringLife.value = false
  }
}

onMounted(loadInitialData)
</script>

<template>
  <div class="h-full w-full flex items-center justify-center sm:p-4 bg-neutral-200">
    <main
      class="w-full h-full sm:max-w-[520px] sm:h-[92vh] sm:rounded-2xl sm:shadow-xl sm:border sm:border-neutral-300/70 bg-wechat-bg flex flex-col overflow-hidden"
    >
      <ChatHeader
        :status="status"
        :characters="characters"
        :unread-ids="unreadIds"
        :typing="typing"
        :connected="connected"
        :auto-play="autoPlay"
        @toggle-tts="handleToggleTts"
        @toggle-auto-play="toggleAutoPlay"
        @open-life="drawerOpen = true"
        @open-settings="settingsOpen = true"
        @select-character="handleSelectCharacter"
      />

      <div
        v-if="errorBanner"
        class="px-4 py-2 text-xs bg-red-50 text-red-600 border-b border-red-200/70 shrink-0"
      >
        {{ errorBanner }}
      </div>

      <section ref="listRef" class="flex-1 overflow-y-auto px-3.5 py-3">
        <div
          v-if="messages.length === 0"
          class="h-full flex flex-col items-center justify-center text-neutral-400 text-sm select-none"
        >
          <p class="text-neutral-500 font-medium">{{ status?.name || 'SoulCast' }}</p>
          <p class="text-xs mt-1">发句话打个招呼吧，或者点右上角看看她今天在干嘛</p>
        </div>

        <MessageBubble
          v-for="(msg, idx) in messages"
          :key="msg.id"
          :message="msg"
          :time-divider="getTimeDivider(idx)"
          :avatar-text="status?.name?.slice(0, 1) || '豆'"
          :avatar-url="status?.avatar || ''"
          @retry-tts="handleRetryTts"
        />
      </section>

      <InputBar :disabled="false" @send="handleSend" />

      <LifeDrawer
        :open="drawerOpen"
        :logs="lifeLogs"
        :triggering="triggeringLife"
        :character-name="status?.name || '她'"
        @close="drawerOpen = false"
        @trigger-life="handleTriggerLife"
      />

      <SettingsModal
        :open="settingsOpen"
        :character-id="activeCharacterId || status?.id || 'tiandou'"
        :character-name="status?.name || '角色'"
        @close="settingsOpen = false"
        @saved="handleSettingsSaved"
      />
    </main>
  </div>
</template>
