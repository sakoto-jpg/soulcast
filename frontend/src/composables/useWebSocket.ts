import { ref, onUnmounted } from 'vue'
import type { WSEvent } from '../types'

export function useWebSocket(onEvent: (event: WSEvent) => void) {
  const connected = ref(false)
  let ws: WebSocket | null = null
  let reconnectTimer: number | null = null
  let pingTimer: number | null = null
  let retryMs = 1000
  let closedManually = false

  function connect() {
    if (closedManually) return
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const url = `${protocol}//${window.location.host}/ws`
    ws = new WebSocket(url)

    ws.onopen = () => {
      connected.value = true
      retryMs = 1000
      if (pingTimer) window.clearInterval(pingTimer)
      pingTimer = window.setInterval(() => {
        if (ws?.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: 'ping' }))
        }
      }, 25000)
    }

    ws.onmessage = (e) => {
      try {
        const parsed = JSON.parse(e.data) as WSEvent
        onEvent(parsed)
      } catch {
        // ignore malformed frames
      }
    }

    ws.onclose = () => {
      connected.value = false
      if (pingTimer) {
        window.clearInterval(pingTimer)
        pingTimer = null
      }
      if (!closedManually) {
        reconnectTimer = window.setTimeout(() => {
          retryMs = Math.min(retryMs * 1.6, 15000)
          connect()
        }, retryMs)
      }
    }

    ws.onerror = () => {
      ws?.close()
    }
  }

  function sendMessage(content: string, characterId?: string): boolean {
    if (ws?.readyState !== WebSocket.OPEN) return false
    ws.send(
      JSON.stringify({
        type: 'send_message',
        content,
        character_id: characterId,
      }),
    )
    return true
  }

  onUnmounted(() => {
    closedManually = true
    if (reconnectTimer) window.clearTimeout(reconnectTimer)
    if (pingTimer) window.clearInterval(pingTimer)
    ws?.close()
  })

  connect()
  return { connected, sendMessage }
}
