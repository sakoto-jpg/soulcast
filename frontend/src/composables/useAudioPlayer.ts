import { ref } from 'vue'

interface QueueItem {
  id: number
  url: string
}

const playingId = ref<number | null>(null)
const autoPlay = ref(true)
const queue: QueueItem[] = []
const playedAutoIds = new Set<number>()
let currentAudio: HTMLAudioElement | null = null

function playItem(item: QueueItem) {
  if (currentAudio) {
    currentAudio.pause()
    currentAudio = null
  }
  const audio = new Audio(item.url)
  currentAudio = audio
  playingId.value = item.id

  const finishAndNext = () => {
    if (playingId.value === item.id) {
      playingId.value = null
      currentAudio = null
    }
    const next = queue.shift()
    if (next) {
      playItem(next)
    }
  }

  audio.onended = finishAndNext
  audio.onerror = finishAndNext
  audio.play().catch(() => {
    // 若浏览器策略拦截自动播放，静默重置状态，用户仍可手动点击播放
    if (playingId.value === item.id) {
      playingId.value = null
      currentAudio = null
    }
  })
}

export function useAudioPlayer() {
  function toggle(messageId: number, audioUrl: string) {
    // 手动点击时清空待播队列，避免与用户点选冲突
    queue.length = 0

    if (playingId.value === messageId && currentAudio) {
      currentAudio.pause()
      currentAudio.currentTime = 0
      currentAudio = null
      playingId.value = null
      return
    }
    playItem({ id: messageId, url: audioUrl })
  }

  function enqueueAutoPlay(messageId: number, audioUrl: string) {
    if (!autoPlay.value || !audioUrl) return
    if (playedAutoIds.has(messageId)) return
    playedAutoIds.add(messageId)

    if (playingId.value === null) {
      playItem({ id: messageId, url: audioUrl })
    } else if (!queue.some((q) => q.id === messageId)) {
      queue.push({ id: messageId, url: audioUrl })
      // 保持按消息 ID 升序播放，避免多气泡异步合成乱序
      queue.sort((a, b) => a.id - b.id)
    }
  }

  function toggleAutoPlay() {
    autoPlay.value = !autoPlay.value
    if (!autoPlay.value) {
      queue.length = 0
    }
  }

  return { playingId, autoPlay, toggle, enqueueAutoPlay, toggleAutoPlay }
}
