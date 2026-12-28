"""The web requests the box makes. Paths and fields follow the C10 v1.1.0.4 firmware."""
from __future__ import annotations

import logging
import re
import secrets
import time

from aiohttp import web

from .bus import topics
from .events import IDENTIFIED
from .hub import CATS, CONFIG, NOTIFY, Hub
from .web import HttpError, errors, read_json, reply

log = logging.getLogger("upet.cloud")
SN = re.compile(r"[A-Za-z0-9_-]{6,40}")
OWNER_ID = 100001   # the one user of this server
MAX_REPLY = 3000   # the box reads replies into a 3072-byte buffer


def hm(text: str) -> tuple[int, int]:
    h, m = text.split(":")
    return int(h), int(m)


def period(p: dict, id_field: str) -> dict:
    (sh, sm), (eh, em) = hm(p["start"]), hm(p["end"])
    return {id_field: 1, "openSwitch": int(p["on"]), "startTimeHour": sh, "startTimeMinute": sm,
            "endTimeHour": eh, "endTimeMinute": em}


def box_config(box: dict, offset: int) -> dict:
    c = box["config"]
    sign, minutes = "-" if offset < 0 else "+", abs(offset) // 60
    return {
        "configId": 1, "serialNumber": box["sn"], "name": box["name"],
        "controlBoardSwitch": int(c["child_lock"]), "sensorSwitch": int(c["auto_clean"]),
        "lazyTime": c["clean_delay_min"] * 60, "litterType": int(c["shake_mode"]),
        # The box adds offsetSeconds to UTC, so it already contains daylight saving time.
        "gmtTimezone": f"GMT{sign}{minutes // 60:02d}:{minutes % 60:02d}", "dst": 0,
        "offsetSeconds": offset, "uplogLevel": 0, "uplogSwitch": 0, "forcedUpgradeSwitch": 0,
        "lightTimeConfigList": [period(c["light_off"], "lightTimeConfigId")],
        "disturbTimeConfigList": [period(c["quiet"], "disturbTimeConfigId")],
        "taskConfigList": [{"timeTaskConfigId": i + 1, "openSwitch": int(t["on"]),
                            "timeHour": hm(t["time"])[0], "timeMinute": hm(t["time"])[1]}
                           for i, t in enumerate(c["schedule"])],
    }


def ok(data) -> web.Response:
    return reply({"code": 0, "message": "success", "data": data})


class Cloud:
    """The firmware doesn't send its token with every request (settings and cats lack it),
    so requests can't be rejected without one. Keep this port on a trusted network."""

    def __init__(self, hub: Hub, mqtt_password: str, instance: str):
        self.hub, self.store = hub, hub.store
        self.mqtt_password, self.instance = mqtt_password, instance
        self.routes = {
            "/user-service-rest/v2/robot-login": self.login,
            "/v1/ubtechinc-im-manager/im/login": self.mqtt_login,
            "/user-service-rest/v2/robot/common/bind/accessId": self.bind,
            "/user-service-rest/v2/robot/common/queryMemberList": self.members,
            "/catbox-server/app/box/config": self.config,
            "/catbox-server/app/notify/config": self.notifications,
            "/catbox-server/app/cat/info": self.cats,
            "/catbox-server/app/box/forcedUpgradeSwitch": self.noted,
            "/catbox-server/app/box/reset": self.noted,
        }

    def app(self) -> web.Application:
        app = web.Application(middlewares=[errors], client_max_size=64 * 1024)
        app.router.add_route("*", r"/{path:(?!homeassistant$).*}", self.answer)
        return app

    async def answer(self, req: web.Request) -> web.Response:
        res, sent = await self.route(req), None
        if isinstance(res, tuple):
            res, sent = res
        if len(res.body) > MAX_REPLY:
            log.error("reply to %s is too long for the box", req.path)
            req.transport.abort()
            return res
        res.force_close()   # one request per connection, like the original cloud
        await res.prepare(req)
        await res.write_eof()
        if sent:
            sent()
        return res

    async def route(self, req: web.Request) -> web.Response | tuple:
        """The reply, or the reply and what to do once it's really sent."""
        if req.path == "/health":   # lets the pairing dialog check that an address leads here
            return reply({"instance": self.instance})
        if req.path == "/v1/client-auth-service/api/timestamp":
            return reply({"timestamp": int(time.time())})   # seconds: the box reads a 32-bit number
        if req.path == "/v1/upgrade-rest/version/upgradable":
            return reply([])   # never offer firmware updates
        box = self._box(req)
        if req.path == "/catbox-server/box/config/switch/board/update":
            return self.child_lock(await read_json(req), box)
        if handler := self.routes.get(req.path):
            return handler(req, box)
        log.warning("unknown request: %s %s", req.method, req.path)
        raise HttpError(404, "not found")

    def _box(self, req: web.Request) -> dict:
        sn = req.headers.get("x-ubt-deviceid") or req.query.get("serialNumber", "")
        if not SN.fullmatch(sn):
            raise HttpError(400, "missing serial number")
        box = self.store.box(sn)
        if not box:
            log.info("new box %s", sn)
            box = self.store.add_box(sn, secrets.token_urlsafe(18))
        return box

    def _learn_owner(self, box: dict, value: str | None) -> None:
        """The box tells us which user it belongs to; remember it for the member list."""
        if value and value.isdigit() and 0 < int(value) < 2 ** 31 and int(value) != box["owner_id"]:
            box["owner_id"] = int(value)
            self.store.update_box(box["sn"], owner_id=box["owner_id"])

    def _synced(self, box: dict, kind: int, data) -> tuple:
        sn = box["sn"]
        version = self.hub.get(sn).wanted[kind]
        return ok(data), lambda: self.hub.mark_served(sn, kind, version)

    # -- login ------------------------------------------------------------
    def login(self, req: web.Request, box: dict) -> web.Response:
        return reply({"token": box["token"], "expireAt": int(time.time()) + 30 * 86400,
                      "user": {"userId": box["im_id"], "userName": box["sn"]}})

    def mqtt_login(self, req: web.Request, box: dict) -> web.Response:
        up, down = topics(box["sn"])
        self.hub.wake(box["sn"])
        return ok({"clientId": box["sn"], "mqttUserName": "box", "mqttPassword": self.mqtt_password,
                   "pubTopic": up, "subTopic": down, "refreshToken": box["token"], "uid": str(box["im_id"])})

    def bind(self, req: web.Request, box: dict) -> web.Response:
        self._learn_owner(box, req.query.get("bindUserId"))
        return ok(secrets.token_hex(16))

    def members(self, req: web.Request, box: dict) -> web.Response:
        # The box asks this as part of every login, also while pairing and before it knows its owner.
        # Without an answer it never finishes the login; a list without an owner deactivates it.
        return reply([{"userId": box["owner_id"] or OWNER_ID, "isAdmin": 1, "roleType": 0, "nickname": "Owner",
                       "userName": "owner", "relationDate": "", "iconPath": ""}])

    # -- settings and cats ------------------------------------------------
    def config(self, req: web.Request, box: dict) -> tuple:
        self._learn_owner(box, req.query.get("userId"))
        return self._synced(box, CONFIG, box_config(box, self.store.utc_offset()))

    def notifications(self, req: web.Request, box: dict) -> tuple:
        return self._synced(box, NOTIFY, [])

    def cats(self, req: web.Request, box: dict) -> tuple:
        self._learn_owner(box, req.query.get("userId"))
        last = {r["cat_id"]: r["t"] for r in self.store.rows(
            "SELECT cat_id, MAX(ts) t FROM events WHERE type=0 AND event_type=? GROUP BY cat_id", IDENTIFIED)}
        return self._synced(box, CATS, [
            {"catInfoId": c["id"], "userId": box["owner_id"] or 0, "nickname": c["name"][:24], "weight": c["weight"],
             "isSure": 1, "lastWeigthTimestamp": last.get(c["id"], 0)} for c in self.store.cats()])   # their spelling

    def child_lock(self, data: dict, box: dict) -> web.Response:
        """Changed on the box itself."""
        value = data.get("controlBoardSwitch")
        if value in (0, 1):
            self.store.update_box(box["sn"], config={**box["config"], "child_lock": bool(value)})
            self.hub.changed()
        return ok(None)

    def noted(self, req: web.Request, box: dict) -> web.Response:
        log.info("%s called %s", box["sn"], req.path)
        return ok(None)
