"""The web interface's JSON API."""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import tempfile
import time
from pathlib import Path

import aiohttp
from aiohttp import web

from . import config, forms, pairing
from .access import Access
from .cloud import OWNER_ID
from .hub import ACTIONS, CATS, CONFIG, STEPS, CommandError, Hub
from .link import Link
from .network import Network
from .official.client import REGIONS, ImportFailed
from .official.importer import ARCHIVE, Importer
from .reports import Reports
from .static import Static
from .store import MAX_CATS
from .web import HttpError, errors, read_json, reply

log = logging.getLogger("upet.webapi")
MAX_BODY = 64 * 1024
MAX_BACKUP = 200 * 1024 * 1024
# Home Assistant shows the interface in a frame on its own address.
SECURITY = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'none'; "
                               f"frame-ancestors {"'self'" if config.IN_HOME_ASSISTANT else "'none'"}",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


def number(req: web.Request, name: str) -> int:
    return int(req.match_info[name])


class WebApi:
    def __init__(self, hub: Hub, reports: Reports, link: Link, network: Network, instance: str):
        self.hub, self.store, self.network, self.instance = hub, hub.store, network, instance
        self.access = Access()
        self.reports, self.link = reports, link
        self.importer = Importer(hub)

    def app(self) -> web.Application:
        app = web.Application(middlewares=[errors, self.guard], client_max_size=MAX_BODY)
        app.on_response_prepare.append(self.headers)
        r = app.router
        r.add_get("/health", self.health)
        r.add_get("/api/state", self.state)
        r.add_get("/api/stream", self.stream)
        r.add_get("/api/events", self.events)
        r.add_patch(r"/api/events/{id:\d+}", self.assign)

        r.add_patch("/api/boxes/{sn}", self.change_box)
        r.add_delete("/api/boxes/{sn}", self.remove_box)
        r.add_post("/api/boxes/{sn}/action", self.action)
        r.add_post("/api/boxes/{sn}/bin-emptied", self.bin_emptied)

        r.add_post("/api/cats", self.add_cat)
        r.add_patch(r"/api/cats/{id:\d+}", self.change_cat)
        r.add_delete(r"/api/cats/{id:\d+}", self.remove_cat)
        r.add_get(r"/api/cats/{id:\d+}/photo", self.photo)
        r.add_get(r"/api/cats/{id:\d+}/months", self.months)

        r.add_get("/api/import", self.import_status)
        r.add_post("/api/import", self.start_import)
        r.add_delete("/api/import", self.cancel_import)
        r.add_post("/api/import/apply", self.apply_import)
        r.add_get("/api/import/archive", self.archive)
        r.add_get("/api/backup", self.backup)
        r.add_post("/api/backup", self.restore)

        r.add_get("/api/homeassistant", self.link_details)
        r.add_post("/api/homeassistant/key", self.replace_link_key)
        r.add_post("/api/timezone", self.timezone)
        r.add_post("/api/pairing", self.pairing)
        if config.IN_HOME_ASSISTANT:
            r.add_post("/api/direct-link", self.direct_link)
            r.add_get("/open", self.access.open_link)
        if config.SIM_URL:
            r.add_post("/api/sim/{action:ble|action}", self.sim)
        r.add_get("/{path:.*}", Static(config.ROOT / "web"))
        return app

    @web.middleware
    async def guard(self, req: web.Request, handler) -> web.StreamResponse:
        if req.path != "/health":
            self.access.check(req)
        try:
            res = await handler(req)
        except forms.Invalid as err:
            raise HttpError(400, str(err)) from None
        except (CommandError, ImportFailed) as err:
            raise HttpError(409, str(err)) from None
        if res is None:   # something was changed
            self.hub.changed()
            return reply({"ok": True})
        return res

    @staticmethod
    async def headers(req: web.Request, res: web.StreamResponse) -> None:
        res.headers.update(SECURITY)
        res.headers.setdefault("Cache-Control", "no-store")
        res.headers["Server"] = "litter-box"

    # -- reading ----------------------------------------------------------
    async def health(self, req: web.Request) -> web.Response:
        """For Docker and Home Assistant: 503 while boxes can't connect."""
        ok = bool(self.hub.bus.client)
        return reply({"ok": ok, "version": config.VERSION}, 200 if ok else 503)

    async def stream(self, req: web.Request) -> web.StreamResponse:
        res = web.StreamResponse(headers={"Content-Type": "text/event-stream", "X-Accel-Buffering": "no"})
        await res.prepare(req)
        with self.hub.listener() as changes:
            await res.write(b"data: hello\n\n")
            while True:
                try:
                    await asyncio.wait_for(changes.get(), 20)
                    await res.write(b"data: changed\n\n")
                except TimeoutError:
                    await res.write(b": ping\n\n")
                except ConnectionError:   # the page was closed
                    return res

    async def state(self, req: web.Request) -> web.Response:
        return reply({
            "version": config.VERSION, "boxes": self.reports.boxes(), "cats": self.reports.cats(),
            "unknown_week": self.reports.unknown_week(), "homeassistant_connected": bool(self.link.sockets),
            "mqtt_connected": bool(self.hub.bus.client), "now": time.time() * 1000,
            "timezone": self.store.get("timezone"), "archive": ARCHIVE.is_file(),
            "simulated": bool(config.SIM_URL), "cloud_simulated": bool(config.CLOUD_URL),
            "import_possible": bool(config.CLOUD_KEY), "embedded": self.access.through_home_assistant(req),
            "web_tls_port": self.network.web_tls_port, "host": self.store.get("host") or self.network.host})

    async def events(self, req: web.Request) -> web.Response:
        try:
            days = min(max(int(req.query.get("days", 30)), 1), 730)
        except ValueError:
            raise HttpError(400, "Days must be a number.") from None
        return reply({"events": self.reports.events(days, req.query.get("cat", ""))})

    async def months(self, req: web.Request) -> web.Response:
        return reply({"months": self.reports.months(number(req, "id"))})

    async def photo(self, req: web.Request) -> web.Response:
        photo = self.store.one("SELECT type, data FROM photos WHERE cat_id=?", number(req, "id"))
        if not photo:
            raise HttpError(404, "No photo.")
        return web.Response(body=photo["data"], content_type=photo["type"])

    # -- boxes ------------------------------------------------------------
    def box(self, req: web.Request) -> dict:
        box = self.store.box(req.match_info["sn"])
        if not box:
            raise HttpError(404, "Unknown box.")
        return box

    async def change_box(self, req: web.Request) -> None:
        self.hub.change_settings(self.box(req), await read_json(req))

    async def bin_emptied(self, req: web.Request) -> None:
        self.store.bin_emptied(self.box(req)["sn"])

    async def action(self, req: web.Request) -> None:
        sn, data = self.box(req)["sn"], await read_json(req)
        action, step = data.get("action"), data.get("step", "start")
        if action not in ACTIONS or step not in STEPS:
            raise HttpError(400, "Unknown action.")
        if action == "empty" and step == "start" and data.get("confirm") is not True:
            raise HttpError(400, "Emptying the litter has to be confirmed.")
        await self.hub.operate(sn, action, step)

    async def remove_box(self, req: web.Request) -> None:
        sn = self.box(req)["sn"]
        if self.hub.get(sn).online:
            raise HttpError(409, "Only a box that is offline can be removed.")
        self.store.run("DELETE FROM boxes WHERE sn=?", sn)
        self.hub.live.pop(sn, None)

    # -- cats and visits --------------------------------------------------
    async def add_cat(self, req: web.Request) -> None:
        if len(self.store.cats()) >= MAX_CATS:
            raise HttpError(400, f"You can add up to {MAX_CATS} cats.")
        self.store.add_cat(**forms.cat({"follow": False, **await read_json(req)}))
        self.hub.invalidate(CATS)

    async def change_cat(self, req: web.Request) -> None:
        old = self.store.one("SELECT * FROM cats WHERE id=?", number(req, "id"))
        if not old:
            raise HttpError(404, "Unknown cat.")
        self.store.update_cat(old["id"], **forms.cat({**old, "follow": bool(old["follow"]), **await read_json(req)}))
        self.hub.invalidate(CATS)

    async def remove_cat(self, req: web.Request) -> None:
        self.store.delete_cat(number(req, "id"))
        self.hub.invalidate(CATS)

    async def assign(self, req: web.Request) -> None:
        cat = (await read_json(req)).get("cat_id")
        if type(cat) is not int or (cat and not self.store.one("SELECT 1 FROM cats WHERE id=?", cat)):
            raise HttpError(400, "Unknown cat.")
        self.store.assign_visit(number(req, "id"), cat)

    # -- import, backup and restore ---------------------------------------
    async def import_status(self, req: web.Request) -> web.Response:
        return reply(self.importer.status)

    async def start_import(self, req: web.Request) -> None:
        self.importer.start(**forms.account(await read_json(req), REGIONS))

    async def cancel_import(self, req: web.Request) -> None:
        self.importer.clear()

    async def apply_import(self, req: web.Request) -> web.Response:
        data = await read_json(req)
        return reply(self.importer.apply(data.get("id"), forms.flag(data, "settings")))

    async def archive(self, req: web.Request) -> web.Response:
        if not ARCHIVE.is_file():
            raise HttpError(404, "Nothing has been imported yet.")
        return self.download(ARCHIVE.read_bytes(), "application/zip", ARCHIVE.name)

    async def backup(self, req: web.Request) -> web.Response:
        with tempfile.TemporaryDirectory(dir=config.DATA) as folder:
            file = Path(folder) / "copy.db"
            self.store.save_copy(file)
            return self.download(file.read_bytes(), "application/vnd.sqlite3",
                                 f"litter-box-{self.store.now():%Y-%m-%d}.db")

    @staticmethod
    def download(body: bytes, kind: str, name: str) -> web.Response:
        return web.Response(body=body, content_type=kind,
                            headers={"Content-Disposition": f'attachment; filename="{name}"'})

    async def restore(self, req: web.Request) -> None:
        with tempfile.TemporaryDirectory(dir=config.DATA) as folder:
            file, size = Path(folder) / "upload.db", 0
            with file.open("wb") as f:
                async for part in req.content.iter_chunked(1024 * 1024):
                    size += len(part)
                    if size > MAX_BACKUP:
                        raise HttpError(413, "This file is too large for a backup.")
                    f.write(part)
            self.store.save_copy(config.DATA / "upet-before-restore.db")
            try:
                self.store.restore(file)
            except sqlite3.DatabaseError as err:
                log.warning("restore refused: %s", err)
                raise HttpError(400, "This file isn't a usable backup of this app. Nothing was changed.") from None
        self.store.set("host", None)   # the backup may come from a server with another address
        self.importer.clear()
        self.hub.reset()
        await self.link.close()   # the key may be another one now
        await self.link.announce()

    # -- connections ------------------------------------------------------
    async def link_details(self, req: web.Request) -> web.Response:
        """What the user enters in Home Assistant."""
        return reply({"host": self.store.get("host") or self.network.host, "port": self.network.box_port, "key": self.link.key})

    async def replace_link_key(self, req: web.Request) -> None:
        await self.link.replace_key()
        await self.link.announce()

    async def timezone(self, req: web.Request) -> None:
        self.store.set("timezone", forms.timezone(await read_json(req)))
        self.hub.invalidate(CONFIG)

    async def pairing(self, req: web.Request) -> web.Response:
        """Hands out what the box must be told over Bluetooth."""
        data = await read_json(req)
        host, port = pairing.address(data), self.network.box_port
        if data.get("skip_check") is not True and (problem := await pairing.problem(host, port, self.instance)):
            raise HttpError(409, problem)
        self.store.set("host", host)
        return reply({"url": f"https://{host}:{port}", "owner_id": OWNER_ID})

    async def direct_link(self, req: web.Request) -> web.Response:
        """A page of its own outside Home Assistant, which Bluetooth and passwords need."""
        if not self.network.web_tls_port or not self.network.host:
            raise HttpError(409, "This page has no port. In Home Assistant, set port 8444 "
                                 "under Network in this app's configuration, then restart the app.")
        return reply({"url": self.access.create_link(self.network.host, self.network.web_tls_port)})

    async def sim(self, req: web.Request) -> web.Response:
        """Demo only: passes Bluetooth messages and button presses to the simulated box."""
        try:
            async with (aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45)) as session,
                        session.post(f"{config.SIM_URL}/{req.match_info['action']}", data=await req.read()) as res):
                return web.Response(status=res.status, body=await res.read(), content_type=res.content_type)
        except (aiohttp.ClientError, TimeoutError):
            raise HttpError(503, "The simulated box isn't running.") from None
