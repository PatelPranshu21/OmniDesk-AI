import asyncio
import logging
import uuid
from collections import defaultdict

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class OrganizationConnectionManager:
    """In-process WebSocket connection manager scoped strictly by organization_id.

    Designed with a simple publish interface so it can be backed by Redis Pub/Sub
    when scaling to multiple backend instances.
    """

    def __init__(self) -> None:
        self._connections: dict[uuid.UUID, set[WebSocket]] = defaultdict(set)
        self._active_conversations: dict[WebSocket, uuid.UUID | None] = {}
        self._lock = asyncio.Lock()

    async def connect(self, org_id: uuid.UUID, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[org_id].add(websocket)
            self._active_conversations[websocket] = None

    async def disconnect(self, org_id: uuid.UUID, websocket: WebSocket) -> None:
        async with self._lock:
            self._active_conversations.pop(websocket, None)
            sockets = self._connections.get(org_id)
            if sockets and websocket in sockets:
                sockets.remove(websocket)
                if not sockets:
                    del self._connections[org_id]

    async def set_active_conversation(
        self,
        websocket: WebSocket,
        conversation_id: uuid.UUID | None,
    ) -> None:
        async with self._lock:
            if websocket in self._active_conversations:
                self._active_conversations[websocket] = conversation_id

    def is_conversation_actively_viewed(
        self,
        org_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> bool:
        sockets = self._connections.get(org_id)
        if not sockets:
            return False
        return any(self._active_conversations.get(ws) == conversation_id for ws in sockets)

    async def broadcast_to_org(self, org_id: uuid.UUID, event: dict) -> None:
        async with self._lock:
            targets = list(self._connections.get(org_id, ()))

        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(event)
            except Exception:
                stale.append(ws)

        if stale:
            async with self._lock:
                sockets = self._connections.get(org_id)
                if sockets:
                    for ws in stale:
                        sockets.discard(ws)
                    if not sockets:
                        del self._connections[org_id]


ws_manager = OrganizationConnectionManager()
