import { ref } from 'vue'

export interface AudioFrame {
  playing: boolean
  messageId: number | null
  volume: number
  emotion: string
}

type AudioFrameListener = (frame: AudioFrame) => void

interface QueueItem {
  id: number
  url: string
  emotion: string
}

// 极短静音 WAV，用于在移动端用户手势中预热解锁 HTMLAudioElement
const SILENT_WAV =
  'data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA'

const playingId = ref<number | null>(null)
const activeEmotion = ref<string>('')
const lipSyncVolume = ref<number>(0)
const autoPlay = ref(true)

const queue: QueueItem[] = []
const playedAutoIds = new Set<number>()
const frameListeners = new Set<AudioFrameListener>()

let sharedAudio: HTMLAudioElement | null = null
let audioUnlocked = false
let audioCtx: AudioContext | null = null
let analyser: AnalyserNode | null = null
let timeDomainBuf: Uint8Array<ArrayBuffer> | null = null
let rafId: number | null = null

function getAudio(): HTMLAudioElement {
  if (!sharedAudio) {
    sharedAudio = new Audio()
    sharedAudio.preload = 'auto'
    sharedAudio.crossOrigin = 'anonymous'
  }
  return sharedAudio
}

function ensureAnalyser(audio: HTMLAudioElement) {
  if (audioCtx && analyser) {
    if (audioCtx.state === 'suspended') {
      audioCtx.resume().catch(() => {})
    }
    return
  }
  const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!Ctx) return
  try {
    audioCtx = new Ctx()
    const source = audioCtx.createMediaElementSource(audio)
    analyser = audioCtx.createAnalyser()
    analyser.fftSize = 256
    analyser.smoothingTimeConstant = 0.65
    source.connect(analyser)
    analyser.connect(audioCtx.destination)
    timeDomainBuf = new Uint8Array(new ArrayBuffer(analyser.fftSize))
  } catch {
    // 浏览器环境不支持时静默降级，不影响正常音频播放
    audioCtx = null
    analyser = null
  }
}

function notifyListeners(volume: number) {
  const frame: AudioFrame = {
    playing: playingId.value !== null,
    messageId: playingId.value,
    volume,
    emotion: activeEmotion.value,
  }
  for (const cb of frameListeners) {
    try {
      cb(frame)
    } catch {
      // ignore listener errors
    }
  }
}

function startMeterLoop() {
  if (rafId !== null) return
  const tick = () => {
    if (playingId.value === null) {
      lipSyncVolume.value = 0
      notifyListeners(0)
      rafId = null
      return
    }
    let vol = 0
    if (analyser && timeDomainBuf) {
      analyser.getByteTimeDomainData(timeDomainBuf)
      let sumSq = 0
      for (let i = 0; i < timeDomainBuf.length; i++) {
        const norm = (timeDomainBuf[i] - 128) / 128
        sumSq += norm * norm
      }
      const rms = Math.sqrt(sumSq / timeDomainBuf.length)
      // 映射到适合 VRM 口型驱动的 0~1 区间
      vol = Math.min(1, Math.max(0, rms * 3.8))
    }
    lipSyncVolume.value = vol
    notifyListeners(vol)
    rafId = window.requestAnimationFrame(tick)
  }
  rafId = window.requestAnimationFrame(tick)
}

function stopMeterLoop() {
  if (rafId !== null) {
    window.cancelAnimationFrame(rafId)
    rafId = null
  }
  lipSyncVolume.value = 0
  notifyListeners(0)
}

function playItem(item: QueueItem) {
  const audio = getAudio()
  audio.pause()
  audio.onended = null
  audio.onerror = null

  playingId.value = item.id
  activeEmotion.value = item.emotion || ''
  audio.src = item.url

  ensureAnalyser(audio)
  startMeterLoop()

  const finishAndNext = () => {
    if (playingId.value === item.id) {
      playingId.value = null
      activeEmotion.value = ''
    }
    const next = queue.shift()
    if (next) {
      playItem(next)
    } else {
      stopMeterLoop()
    }
  }

  audio.onended = finishAndNext
  audio.onerror = finishAndNext
  audio.play().catch(() => {
    // 若浏览器策略拦截自动播放，静默重置状态，用户仍可手动点击播放
    if (playingId.value === item.id) {
      playingId.value = null
      activeEmotion.value = ''
    }
    stopMeterLoop()
  })
}

export function useAudioPlayer() {
  function unlockAudio() {
    if (audioUnlocked) return
    const audio = getAudio()
    ensureAnalyser(audio)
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

  function toggle(messageId: number, audioUrl: string, emotion = '') {
    audioUnlocked = true
    // 手动点击时清空待播队列，避免与用户点选冲突
    queue.length = 0

    const audio = getAudio()
    if (playingId.value === messageId) {
      audio.pause()
      audio.currentTime = 0
      playingId.value = null
      activeEmotion.value = ''
      stopMeterLoop()
      return
    }
    playItem({ id: messageId, url: audioUrl, emotion })
  }

  function enqueueAutoPlay(messageId: number, audioUrl: string, emotion = '') {
    if (!autoPlay.value || !audioUrl) return
    if (playedAutoIds.has(messageId)) return
    playedAutoIds.add(messageId)

    if (playingId.value === null) {
      playItem({ id: messageId, url: audioUrl, emotion })
    } else if (!queue.some((q) => q.id === messageId)) {
      queue.push({ id: messageId, url: audioUrl, emotion })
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

  /** VRM 3D 口型/表情驱动订阅钩子：实时返回当前播放音量包络(0~1)与情绪标签 */
  function onAudioFrame(listener: AudioFrameListener): () => void {
    frameListeners.add(listener)
    return () => {
      frameListeners.delete(listener)
    }
  }

  return {
    playingId,
    activeEmotion,
    lipSyncVolume,
    autoPlay,
    toggle,
    enqueueAutoPlay,
    toggleAutoPlay,
    unlockAudio,
    onAudioFrame,
  }
}
