import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)
router = APIRouter()


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._connections.discard(ws)

    def has_clients(self) -> bool:
        return len(self._connections) > 0

    async def broadcast(self, event: dict) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._connections.discard(ws)


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    app = ws.app
    manager: ConnectionManager = app.state.ws_manager
    chat_service = app.state.chat_service
    default_char_id: str = app.state.settings.default_character_id

    await manager.connect(ws)
    try:
        while True:
            payload = await ws.receive_json()
            msg_type = payload.get("type")
            if msg_type == "ping":
                await ws.send_json({"type": "pong"})
            elif msg_type == "send_message":
                content = str(payload.get("content") or "").strip()
                char_id = str(payload.get("character_id") or default_char_id)
                if not content:
                    continue
                try:
                    await chat_service.handle_user_message(char_id, content)
                except Exception as exc:
                    logger.exception("Error handling WS message: %s", exc)
                    await ws.send_json({"type": "error", "data": {"message": str(exc)}})
    except WebSocketDisconnect:
        manager.disconnect(ws)
    except Exception:
        manager.disconnect(ws)
