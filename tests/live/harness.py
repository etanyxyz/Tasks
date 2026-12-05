"""Live test harness for the Tasks integration, run INSIDE the ha-test container.

Usage:
    docker exec ha-test python3 /config/tests_tasks/harness.py <script.py>

Provides:
    - login (username/password from env TASKS_USER / TASKS_PASS, cached refresh token)
    - WS connection with auth
    - async call(type, **data) -> result payload (raises on error)
    - ensure_config_entry()
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

import aiohttp

BASE = "http://127.0.0.1:8123"
WS = "ws://127.0.0.1:8123/api/websocket"
TOKEN_FILE = "/config/tests_tasks/.token"
CLIENT_ID = "http://localhost/"


async def login(session: aiohttp.ClientSession) -> str:
    """Return a valid access token, using the cached refresh token if possible."""
    if os.path.exists(TOKEN_FILE):
        refresh = open(TOKEN_FILE).read().strip()
        async with session.post(
            f"{BASE}/auth/token",
            data={"grant_type": "refresh_token", "refresh_token": refresh},
        ) as resp:
            if resp.status == 200:
                data = await resp.json()
                return data["access_token"]
    username = os.environ.get("TASKS_USER", "etany")
    password = os.environ.get("TASKS_PASS", "")
    async with session.get(f"{BASE}/auth/providers") as resp:
        providers = await resp.json()
    handler = next(p["type"] for p in providers["providers"] if p["type"] == "homeassistant")
    async with session.post(
        f"{BASE}/auth/login_flow",
        json={"client_id": CLIENT_ID, "handler": [handler, None],
              "redirect_uri": CLIENT_ID},
    ) as resp:
        flow = await resp.json()
    async with session.post(
        f"{BASE}/auth/login_flow/{flow['flow_id']}",
        json={"client_id": CLIENT_ID, "username": username, "password": password},
    ) as resp:
        result = await resp.json()
    if result.get("type") != "create_entry":
        raise SystemExit(f"LOGIN FAILED: {result}")
    async with session.post(
        f"{BASE}/auth/token",
        data={"client_id": CLIENT_ID, "grant_type": "authorization_code",
              "code": result["result"]},
    ) as resp:
        tokens = await resp.json()
    with open(TOKEN_FILE, "w") as fh:
        fh.write(tokens["refresh_token"])
    return tokens["access_token"]


class WSClient:
    """Minimal authenticated HA WebSocket client."""

    def __init__(self, session: aiohttp.ClientSession, token: str):
        self._session = session
        self._token = token
        self._id = 0
        self._ws = None
        self._events: dict[int, list] = {}

    async def connect(self):
        self._ws = await self._session.ws_connect(WS, max_msg_size=0)
        hello = await self._ws.receive_json()
        assert hello["type"] == "auth_required", hello
        await self._ws.send_json({"type": "auth", "access_token": self._token})
        ok = await self._ws.receive_json()
        assert ok["type"] == "auth_ok", ok
        return self

    async def call(self, type_: str, timeout: float = 15, **data):
        self._id += 1
        msg_id = self._id
        await self._ws.send_json({**data, "id": msg_id, "type": type_})
        while True:
            msg = await asyncio.wait_for(self._ws.receive_json(), timeout)
            if msg.get("id") == msg_id and msg["type"] == "result":
                if not msg["success"]:
                    raise RuntimeError(f"{type_} failed: {msg.get('error')}")
                return msg.get("result")
            if msg["type"] == "event" and msg.get("id") in self._events:
                self._events[msg["id"]].append(msg["event"])

    async def subscribe(self, type_: str, **data):
        """Subscribe; returns (msg_id, event_list). Events accumulate."""
        self._id += 1
        msg_id = self._id
        self._events[msg_id] = []
        await self._ws.send_json({**data, "id": msg_id, "type": type_})
        while True:
            msg = await asyncio.wait_for(self._ws.receive_json(), 15)
            if msg.get("id") == msg_id and msg["type"] == "result":
                if not msg["success"]:
                    raise RuntimeError(f"subscribe failed: {msg.get('error')}")
                break
            if msg["type"] == "event" and msg.get("id") in self._events:
                self._events[msg["id"]].append(msg["event"])
        return msg_id, self._events[msg_id]

    async def drain(self, seconds: float = 0.5):
        """Collect pending events for a while."""
        try:
            while True:
                msg = await asyncio.wait_for(self._ws.receive_json(), seconds)
                if msg["type"] == "event" and msg.get("id") in self._events:
                    self._events[msg["id"]].append(msg["event"])
        except asyncio.TimeoutError:
            pass

    async def close(self):
        await self._ws.close()


async def ensure_config_entry(ws: WSClient, session: aiohttp.ClientSession, token: str) -> None:
    """Create the Tasks config entry if missing (REST flow API in 2025.1)."""
    entries = await ws.call("config_entries/get", domain="tasks")
    if entries:
        return
    headers = {"Authorization": f"Bearer {token}"}
    async with session.post(
        f"{BASE}/api/config/config_entries/flow",
        json={"handler": "tasks"}, headers=headers,
    ) as resp:
        flow = await resp.json()
    async with session.post(
        f"{BASE}/api/config/config_entries/flow/{flow['flow_id']}",
        json={}, headers=headers,
    ) as resp:
        result = await resp.json()
    assert result.get("type") == "create_entry", result
    await asyncio.sleep(3)  # let platforms/services register


async def run(script_path: str) -> None:
    async with aiohttp.ClientSession() as session:
        token = await login(session)
        ws = await WSClient(session, token).connect()
        await ensure_config_entry(ws, session, token)
        scope = {"ws": ws, "asyncio": asyncio, "aiohttp": aiohttp}
        code = open(script_path).read()
        exec(compile(code, script_path, "exec"), scope)  # noqa: S102
        if "main" in scope:
            await scope["main"]()
        await ws.close()


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1]))
