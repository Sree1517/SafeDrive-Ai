"""WebSocket connection manager.

Maintains active WebSocket connections and broadcasts
real-time monitoring data to all connected clients.
"""

import json
import logging
import asyncio
from typing import Set
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WebSocketManager:
    """Manages WebSocket connections and broadcasting."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._connections: Set[WebSocket] = set()
            cls._instance._lock = asyncio.Lock()
        return cls._instance

    @property
    def connection_count(self) -> int:
        return len(self._connections)

    async def connect(self, websocket: WebSocket):
        """Accept and register a new WebSocket connection."""
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)
        logger.info("WebSocket connected. Total: %d", self.connection_count)

    async def disconnect(self, websocket: WebSocket):
        """Remove a WebSocket connection."""
        async with self._lock:
            self._connections.discard(websocket)
        logger.info("WebSocket disconnected. Total: %d", self.connection_count)

    async def broadcast(self, data: dict):
        """Send JSON data to all connected WebSocket clients."""
        if not self._connections:
            return

        message = json.dumps(data)
        disconnected = set()

        for ws in list(self._connections):
            try:
                await ws.send_text(message)
            except Exception:
                disconnected.add(ws)

        if disconnected:
            async with self._lock:
                self._connections -= disconnected
            logger.debug("Cleaned up %d dead connections", len(disconnected))

    async def send_personal(self, websocket: WebSocket, data: dict):
        """Send JSON data to a specific WebSocket client."""
        try:
            await websocket.send_text(json.dumps(data))
        except Exception as exc:
            logger.error("Error sending personal message: %s", exc)
