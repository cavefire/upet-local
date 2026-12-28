"""The connection to the Home Assistant component: a WebSocket next to the box's requests.

That port is reachable in every setup, but not protected, so the component has to know a key. The key also
contains the fingerprint of this server's certificate. The component checks it before it sends anything.
docs/protocol.md describes the messages.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import secrets
import ssl
from pathlib import Path

from aiohttp import WSMsgType, web

from . import config, supervisor
from .forms import Invalid
from .hub import ACTIONS, CommandError, Hub
from .reports import Reports
from .web import HttpError

log = logging.getLogger("upet.link")
PATH = "/homeassistant"
PROTOCOL = 1   # raise it when older components can't understand the messages any more
SETTINGS = {"auto_clean", "child_lock", "shake_mode", "clean_delay_min"}


def fingerprint(certificate: Path) -> str:
    der = ssl.PEM_cert_to_DER_cert(certificate.read_text())
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).decode().rstrip("=")


class Link:
    def __init__(self, hub: Hub, reports: Reports, certificate: Path):
        self.hub, self.store, self.reports = hub, hub.store, reports
        self.fingerprint = fingerprint(certificate)
        self.sockets: set[web.WebSocketResponse] = set()

    # -- the key ----------------------------------------------------------
    @property
    def token(self) -> str:
        return self.store.get("link_token") or self._new_token()

    def _new_token(self) -> str:
        token = secrets.token_urlsafe(24)
        self.store.set("link_token", token)
        return token

    @property
    def key(self) -> str:
        return self.token + self.fingerprint

    async def replace_key(self) -> None:
        self._new_token()
        await self.close()

    async def close(self, *_) -> None:
        for ws in list(self.sockets):
            await ws.close()

    @property
    def server_id(self) -> str:
        """Stays the same after a move to another server."""
        if not self.store.get("server_id"):
            self.store.set("server_id", secrets.token_hex(8))
        return self.store.get("server_id")

    async def announce(self) -> None:
        """Inside Home Assistant, the component finds this app by itself."""
        if config.IN_HOME_ASSISTANT:
            await supervisor.announce({"host": await supervisor.hostname(), "port": config.BOX_PORT, "key": self.key})

    # -- the connection ---------------------------------------------------
    async def connect(self, req: web.Request) -> web.WebSocketResponse:
        given = req.headers.get("Authorization", "").removeprefix("Bearer ")
        if not secrets.compare_digest(given.encode(), self.token.encode()):
            raise HttpError(401, "Wrong key.")
        ws = web.WebSocketResponse(heartbeat=30, max_msg_size=64 * 1024)
        await ws.prepare(req)
        self.sockets.add(ws)
        self.hub.changed()
        log.info("Home Assistant connected")
        updates = asyncio.create_task(self._send_updates(ws))
        try:
            async for message in ws:
                if message.type == WSMsgType.TEXT:
                    self.hub.spawn(self._answer(ws, message.data))
        finally:
            updates.cancel()
            self.sockets.discard(ws)
            self.hub.changed()
            log.info("Home Assistant disconnected")
        return ws

    def state(self) -> dict:
        boxes = [{k: v for k, v in b.items() if k != "raw"} for b in self.reports.boxes()]
        return {"type": "state", "protocol": PROTOCOL, "server_id": self.server_id, "version": config.VERSION,
                "boxes": boxes, "cats": self.reports.cats()}

    async def _send_updates(self, ws: web.WebSocketResponse) -> None:
        sent = None
        with self.hub.listener() as changes:
            while not ws.closed:
                state = self.state()
                if state != sent:
                    try:
                        await ws.send_json(state)
                    except ConnectionError:
                        return
                    sent = state
                try:
                    await asyncio.wait_for(changes.get(), 60)   # at least every minute: "visits today" ends at midnight
                except TimeoutError:
                    continue
                while not changes.empty():
                    changes.get_nowait()

    async def _answer(self, ws: web.WebSocketResponse, text: str) -> None:
        number, answer = None, {}
        try:
            data = json.loads(text)
            number = data["id"]
            answer = {"data": await self._command(data)}
        except (CommandError, Invalid) as err:
            answer = {"error": str(err)}
        except (ValueError, KeyError, TypeError):
            answer = {"error": "The command isn't valid."}
        except Exception:
            log.exception("command failed")
            answer = {"error": "Something went wrong on the server."}
        try:
            await ws.send_json({"type": "result", "id": number, **answer})
        except ConnectionError:
            log.warning("Home Assistant left before it got an answer")

    async def _command(self, data: dict):
        command = data["command"]
        if command == "photo":
            photo = self.store.one("SELECT type, data FROM photos WHERE cat_id=?", int(data["cat"]))
            if not photo:
                raise CommandError("This cat has no photo.")
            return {"type": photo["type"], "content": base64.b64encode(photo["data"]).decode()}
        box = self.store.box(str(data["sn"]))
        if not box:
            raise CommandError("Unknown box.")
        log.info("command from Home Assistant: %s", str(command)[:20])
        await self._operate(box, command, data)
        self.hub.changed()
        return None

    async def _operate(self, box: dict, command: str, data: dict) -> None:
        sn = box["sn"]
        # Emptying all of the litter is left out on purpose: here, one tap or automation would be enough.
        if command in ("clean", "flatten"):
            await self.hub.operate(sn, command, "start")
        elif command in ("pause", "resume"):
            mode = self.hub.mode(sn)
            if mode not in ACTIONS:
                raise CommandError("Nothing is running.")
            await self.hub.operate(sn, mode, command)
        elif command == "bin_emptied":
            self.store.bin_emptied(sn)
        elif command == "settings" and set(data["change"]) <= SETTINGS:
            self.hub.change_settings(box, data["change"])
        else:
            raise CommandError("The command isn't valid.")
