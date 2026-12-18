<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import ChatHeader from './components/ChatHeader.vue'
import ContactSidebar from './components/ContactSidebar.vue'
import InputBar from './components/InputBar.vue'
import LifeDrawer from './components/LifeDrawer.vue'
import MessageBubble from './components/MessageBubble.vue'
import SettingsModal from './components/SettingsModal.vue'
import { useAudioPlayer } from './composables/useAudioPlayer'
import { useWebSocket } from './composables/useWebSocket'
import type { CharacterStatus, CharacterSummary, LifeLogItem, MessageItem, SurfItemData, WSEvent } from './types'

const STORAGE_CHAR_KEY = 'soulcast_active_character'

const { autoPlay, enqueueAutoPlay, toggleAutoPlay, unlockAudio } = useAudioPlayer()

const characters = ref<CharacterSummary[]>([])
const activeCharacterId = ref<string>(localStorage.getItem(STORAGE_CHAR_KEY) || '')
const unreadCounts = ref<Record<string, number>>({})
const status = ref<CharacterStatus | null>(null)
const messages = ref<MessageItem[]>([])
const lifeLogs = ref<LifeLogItem[]>([])
const surfItems = ref<SurfItemData[]>([])
const typing = ref(false)
const drawerOpen = ref(false)
const settingsOpen = ref(false)
const triggeringLife = ref(false)
const triggeringSurf = ref(false)
const errorBanner = ref('')
const listRef = ref<HTMLElement | null>(null)

// 移动端两级视图：默认直接进入上次聊天页（左上角可返回好友列表）
const mobileView = ref<'list' | 'chat'>('chat')
const isDesktop = ref(typeof window !== 'undefined' ? window.innerWidth >= 768 : true)
const viewportHeight = ref<string>('')

const otherUnreadCount = computed(() => {
  const cur = activeCharacterId.value
  return Object.entries(unreadCounts.value).reduce((sum, [cid, count]) => {
    return cid === cur ? sum : sum + count
  }, 0)
})

function scrollToBottom(smooth = false) {
  nextTick(() => {
    if (!listRef.value) return
    listRef.value.scrollTo({
      top: listRef.value.scrollHeight,
      behavior: smooth ? 'smooth' : 'auto',
    })
  })
}

function updateCharacterPreview(characterId: string, patch: Partial<CharacterSummary>) {
  const target = characters.value.find((c) => c.id === characterId)
  if (target) {
    Object.assign(target, patch)
  }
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
  const viewingChat = isDesktop.value || mobileView.value === 'chat'

  if (event.type === 'message' && event.data) {
    const msg = event.data as MessageItem
    updateCharacterPreview(msg.character_id, {
      last_message: msg.content,
      last_message_at: msg.created_at,
    })

    if (!currentId || msg.character_id === currentId) {
      upsertMessage(msg)
      if (msg.role === 'assistant' && msg.audio_status === 'ready' && msg.audio_url) {
        enqueueAutoPlay(msg.id, msg.audio_url, msg.emotion || '')
      }
      if (!viewingChat && msg.role === 'assistant') {
        unreadCounts.value[msg.character_id] = (unreadCounts.value[msg.character_id] || 0) + 1
      }
    } else if (msg.role === 'assistant') {
      unreadCounts.value[msg.character_id] = (unreadCounts.value[msg.character_id] || 0) + 1
    }
  } else if (
    (event.type === 'audio_ready' || event.type === 'audio_failed' || event.type === 'audio_pending') &&
    event.data
  ) {
    const updated = event.data as MessageItem
    if (!currentId || updated.character_id === currentId) {
      upsertMessage(updated)
      if (event.type === 'audio_ready' && updated.audio_status === 'ready' && updated.audio_url) {
        enqueueAutoPlay(updated.id, updated.audio_url, updated.emotion || '')
      }
    }
  } else if (event.type === 'typing' && event.data) {
    if (!currentId || event.data.character_id === currentId) {
      typing.value = Boolean(event.data.typing)
      if (typing.value) scrollToBottom(true)
    }
  } else if (event.type === 'life_log' && event.data) {
    const log = event.data as LifeLogItem
    updateCharacterPreview(log.character_id, {
      activity: log.activity,
      mood: log.mood,
    })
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
  } else if (event.type === 'surf_item' && event.data) {
    const item = event.data as SurfItemData
    if (!currentId || item.character_id === currentId) {
      if (!surfItems.value.some((s) => s.id === item.id)) {
        surfItems.value.unshift(item)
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

async function syncAfterReconnect() {
  try {
    const charsRes = await fetch('/api/characters')
    if (charsRes.ok) {
      characters.value = await charsRes.json()
    }
    if (activeCharacterId.value) {
      await loadCharacterData(activeCharacterId.value, false)
    }
  } catch {
    // 忽略重连同步时的瞬时网络错误
  }
}

const { connected, online, sendMessage } = useWebSocket(handleWsEvent, syncAfterReconnect)

async function loadCharacterData(characterId?: string, resetScroll = true) {
  const qs = characterId ? `?character_id=${encodeURIComponent(characterId)}` : ''
  const msgQs = characterId
    ? `?character_id=${encodeURIComponent(characterId)}&limit=60`
    : '?limit=60'
  const [statusRes, msgRes, lifeRes, surfRes] = await Promise.all([
    fetch(`/api/status${qs}`),
    fetch(`/api/messages${msgQs}`),
    fetch(`/api/life-logs${qs}`),
    fetch(`/api/surf-items${qs}`),
  ])
  if (statusRes.ok) {
    status.value = await statusRes.json()
    if (status.value?.id) {
      activeCharacterId.value = status.value.id
      localStorage.setItem(STORAGE_CHAR_KEY, status.value.id)
      if (isDesktop.value || mobileView.value === 'chat') {
        delete unreadCounts.value[status.value.id]
      }
    }
  }
  if (msgRes.ok) messages.value = await msgRes.json()
  if (lifeRes.ok) lifeLogs.value = await lifeRes.json()
  if (surfRes.ok) surfItems.value = await surfRes.json()
  typing.value = false
  if (resetScroll) {
    scrollToBottom(false)
  }
}

async function loadInitialData() {
  try {
    const charsRes = await fetch('/api/characters')
    if (charsRes.ok) {
      characters.value = await charsRes.json()
    }
    const saved = activeCharacterId.value
    const validSaved = saved && characters.value.some((c) => c.id === saved) ? saved : undefined
    if (characters.value.length === 0) {
      mobileView.value = 'list'
      return
    }
    await loadCharacterData(validSaved)
  } catch {
    errorBanner.value = '加载初始化数据失败，请检查后端服务是否运行'
  }
}

async function handleSelectCharacter(characterId: string) {
  errorBanner.value = ''
  delete unreadCounts.value[characterId]
  mobileView.value = 'chat'
  if (characterId === activeCharacterId.value && status.value?.id === characterId) {
    scrollToBottom(false)
    return
  }
  await loadCharacterData(characterId)
}

function handleBackToList() {
  mobileView.value = 'list'
}

async function handleSettingsSaved() {
  const charsRes = await fetch('/api/characters')
  if (charsRes.ok) {
    characters.value = await charsRes.json()
  }
  await loadCharacterData(activeCharacterId.value || undefined)
}

async function handleSend(text: string) {
  unlockAudio()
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
  unlockAudio()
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

async function handleTriggerSurf(forceShare: boolean) {
  triggeringSurf.value = true
  errorBanner.value = ''
  try {
    const res = await fetch('/api/surf-items/trigger', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        character_id: status.value?.id,
        allow_proactive: true,
        force_share: forceShare,
      }),
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: '冲浪触发失败' }))
      errorBanner.value = err.detail || '冲浪触发失败'
    } else {
      const surfRes = await fetch(`/api/surf-items?character_id=${encodeURIComponent(status.value?.id || '')}`)
      if (surfRes.ok) surfItems.value = await surfRes.json()
    }
  } finally {
    triggeringSurf.value = false
  }
}

function updateViewportMetrics() {
  isDesktop.value = window.innerWidth >= 768
  const vv = window.visualViewport
  if (vv && !isDesktop.value) {
    viewportHeight.value = `${Math.round(vv.height)}px`
    // 软键盘弹出导致可视区变小时，自动滚动消息到底部
    if (vv.height < window.innerHeight * 0.85) {
      scrollToBottom(false)
    }
  } else {
    viewportHeight.value = ''
  }
}

onMounted(() => {
  loadInitialData()
  updateViewportMetrics()
  window.addEventListener('resize', updateViewportMetrics)
  window.visualViewport?.addEventListener('resize', updateViewportMetrics)
})

onUnmounted(() => {
  window.removeEventListener('resize', updateViewportMetrics)
  window.visualViewport?.removeEventListener('resize', updateViewportMetrics)
})
</script>

<template>
  <div
    class="w-full h-[100dvh] flex overflow-hidden bg-wechat-bg"
    :style="viewportHeight ? { height: viewportHeight } : undefined"
  >
    <!-- 左侧好友列表：PC 常驻，手机端在 mobileView === 'list' 时全屏显示 -->
    <div
      class="w-full md:w-auto md:flex shrink-0 h-full"
      :class="mobileView === 'list' ? 'flex' : 'hidden md:flex'"
    >
      <ContactSidebar
        :characters="characters"
        :active-character-id="activeCharacterId"
        :unread-counts="unreadCounts"
        :connected="connected"
        :online="online"
        @select="handleSelectCharacter"
        @open-settings="settingsOpen = true"
      />
    </div>

    <!-- 右侧主聊天区：PC 宽屏铺满剩余空间，手机端在 mobileView === 'chat' 时全屏显示 -->
    <main
      class="flex-1 min-w-0 h-full bg-wechat-bg flex-col overflow-hidden"
      :class="mobileView === 'chat' ? 'flex' : 'hidden md:flex'"
    >
      <ChatHeader
        :status="status"
        :other-unread-count="otherUnreadCount"
        :typing="typing"
        :connected="connected"
        :auto-play="autoPlay"
        @back="handleBackToList"
        @toggle-tts="handleToggleTts"
        @toggle-auto-play="toggleAutoPlay"
        @open-life="drawerOpen = true"
        @open-settings="settingsOpen = true"
      />

      <!-- 断网提示条 -->
      <div
        v-if="!online"
        class="px-4 py-1.5 text-xs bg-amber-50 text-amber-800 border-b border-amber-200/80 flex items-center justify-center gap-1.5 shrink-0"
      >
        <span class="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0" />
        当前网络已断开，恢复后将自动重连
      </div>

      <div
        v-if="errorBanner"
        class="px-4 py-2 text-xs bg-red-50 text-red-600 border-b border-red-200/70 shrink-0"
      >
        {{ errorBanner }}
      </div>

      <section ref="listRef" class="flex-1 overflow-y-auto px-3.5 md:px-6 py-3 md:py-4">
        <div
          v-if="messages.length === 0"
          class="h-full flex flex-col items-center justify-center text-neutral-400 text-sm select-none text-center px-6"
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

      <InputBar :disabled="false" @send="handleSend" @focus="scrollToBottom(false)" />
    </main>

    <LifeDrawer
      :open="drawerOpen"
      :logs="lifeLogs"
      :surf-items="surfItems"
      :triggering="triggeringLife"
      :triggering-surf="triggeringSurf"
      :character-id="activeCharacterId || status?.id || 'tiandou'"
      :character-name="status?.name || '她'"
      @close="drawerOpen = false"
      @trigger-life="handleTriggerLife"
      @trigger-surf="handleTriggerSurf"
    />

    <SettingsModal
      :open="settingsOpen"
      :character-id="activeCharacterId || status?.id || 'tiandou'"
      :character-name="status?.name || '角色'"
      @close="settingsOpen = false"
      @saved="handleSettingsSaved"
    />
  </div>
</template>
