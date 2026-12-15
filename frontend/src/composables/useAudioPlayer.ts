import { ref } from 'vue'

interface QueueItem {
  id: number
  url: string
}

// 极短静音 WAV，用于在移动端用户手势中预热解锁 HTMLAudioElement
const SILENT_WAV =
  'data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA'

const playingId = ref<number | null>(null)
const autoPlay = ref(true)
const queue: QueueItem[] = []
const playedAutoIds = new Set<number>()
let sharedAudio: HTMLAudioElement | null = null
let audioUnlocked = false

function getAudio(): HTMLAudioElement {
  if (!sharedAudio) {
    sharedAudio = new Audio()
    sharedAudio.preload = 'auto'
  }
  return sharedAudio
}

function playItem(item: QueueItem) {
  const audio = getAudio()
  audio.pause()
  audio.onended = null
  audio.onerror = null

  playingId.value = item.id
  audio.src = item.url

  const finishAndNext = () => {
    if (playingId.value === item.id) {
      playingId.value = null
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
    }
  })
}

export function useAudioPlayer() {
  function unlockAudio() {
    if (audioUnlocked) return
    const audio = getAudio()
    if (playingId.value !== null) {
      audioUnlocked = true
      return
    }
    audio.src = SILENT_WAV
    audio.muted = true
    audio
      .play()
      .then(() => {
        audio.pause()
        audio.currentTime = 0
        audio.muted = false
        audioUnlocked = true
      })
      .catch(() => {
        audio.muted = false
      })
  }

  function toggle(messageId: number, audioUrl: string) {
    audioUnlocked = true
    // 手动点击时清空待播队列，避免与用户点选冲突
    queue.length = 0

    const audio = getAudio()
    if (playingId.value === messageId) {
      audio.pause()
      audio.currentTime = 0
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
    if (autoPlay.value) {
      unlockAudio()
    } else {
      queue.length = 0
    }
  }

  return { playingId, autoPlay, toggle, enqueueAutoPlay, toggleAutoPlay, unlockAudio }
}
