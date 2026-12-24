from __future__ import annotations

import asyncio
from typing import Any
from fastapi import WebSocket


class WebSocketManager:
    def __init__(self) -> None:
        self.clients: dict[str, set[WebSocket]] = {}
        self.lock = asyncio.Lock()

    async def connect(self, device_id: str, socket: WebSocket) -> bool:
        async with self.lock:
            first = device_id not in self.clients or not self.clients[device_id]
            self.clients.setdefault(device_id, set()).add(socket)
            return first

    async def disconnect(self, device_id: str, socket: WebSocket) -> bool:
        async with self.lock:
            sessions = self.clients.get(device_id)
            if not sessions:
                return False
            sessions.discard(socket)
            if sessions:
                return False
            self.clients.pop(device_id, None)
            return True

    def is_connected(self, device_id: str) -> bool:
        return bool(self.clients.get(device_id))

    async def connected_device_ids(self) -> list[str]:
        async with self.lock:
            return [device_id for device_id, sessions in self.clients.items() if sessions]

    async def send_to(self, device_id: str, message: dict[str, Any]) -> None:
        async with self.lock:
            sockets = list(self.clients.get(device_id, ()))
        for socket in sockets:
            try:
                await socket.send_json(message)
            except Exception:
                await self.disconnect(device_id, socket)

    async def close_device(self, device_id: str) -> None:
        async with self.lock:
            sockets = list(self.clients.pop(device_id, ()))
        for socket in sockets:
            try:
                await socket.close(code=4401, reason="Device access revoked")
            except Exception:
                pass

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self.lock:
            targets = [(device_id, socket) for device_id, sockets in self.clients.items() for socket in tuple(sockets)]
        for device_id, socket in targets:
            try:
                await socket.send_json(message)
            except Exception:
                await self.disconnect(device_id, socket)
