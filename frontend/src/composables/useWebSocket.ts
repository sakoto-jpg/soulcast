import { ref, onUnmounted } from 'vue'
import type { WSEvent } from '../types'

export function useWebSocket(
  onEvent: (event: WSEvent) => void,
  onReconnect?: () => void,
) {
  const connected = ref(false)
  const online = ref(typeof navigator !== 'undefined' ? navigator.onLine : true)
  let ws: WebSocket | null = null
  let reconnectTimer: number | null = null
  let pingTimer: number | null = null
  let retryMs = 1000
  let closedManually = false
  let hasConnectedOnce = false

  function clearTimers() {
    if (reconnectTimer) {
      window.clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
    if (pingTimer) {
      window.clearInterval(pingTimer)
      pingTimer = null
    }
  }

  function connect() {
    if (closedManually) return
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      return
    }
    clearTimers()

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const url = `${protocol}//${window.location.host}/ws`
    ws = new WebSocket(url)

    ws.onopen = () => {
      connected.value = true
      retryMs = 1000
      if (hasConnectedOnce) {
        onReconnect?.()
      }
      hasConnectedOnce = true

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
      ws = null
      if (pingTimer) {
        window.clearInterval(pingTimer)
        pingTimer = null
      }
      if (!closedManually && online.value) {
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

  function ensureConnected() {
    if (closedManually || !online.value) return
    if (!ws || ws.readyState === WebSocket.CLOSED || ws.readyState === WebSocket.CLOSING) {
      retryMs = 1000
      connect()
    } else if (ws.readyState === WebSocket.OPEN) {
      try {
        ws.send(JSON.stringify({ type: 'ping' }))
      } catch {
        ws.close()
      }
    }
  }

  function onVisibilityChange() {
    if (document.visibilityState === 'visible') {
      ensureConnected()
    }
  }

  function onOnline() {
    online.value = true
    retryMs = 1000
    connect()
  }

  function onOffline() {
    online.value = false
    connected.value = false
    clearTimers()
    ws?.close()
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

  document.addEventListener('visibilitychange', onVisibilityChange)
  window.addEventListener('online', onOnline)
  window.addEventListener('offline', onOffline)

  onUnmounted(() => {
    closedManually = true
    document.removeEventListener('visibilitychange', onVisibilityChange)
    window.removeEventListener('online', onOnline)
    window.removeEventListener('offline', onOffline)
    clearTimers()
    ws?.close()
  })

  connect()
  return { connected, online, sendMessage }
}
