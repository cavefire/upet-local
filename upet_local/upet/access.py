"""Decides who may use the web interface, depending on how a request arrives.

Standalone: everyone in the network. A reverse proxy can restrict that.
In Home Assistant: signed-in users, through its own proxy ("ingress"). The browser only allows Bluetooth on a
page of its own, not inside Home Assistant, so pairing uses a direct address with a link that expires.
"""
from __future__ import annotations

import ipaddress
import re
import secrets
import time

from aiohttp import web

from . import config
from .web import HttpError

INGRESS = {"172.30.32.2", "127.0.0.1"}   # Home Assistant's proxy, and the health check
LINK_SECONDS = 30 * 60
COOKIE = "litterbox"
LOCAL_NAMES = (".local", ".lan", ".home.arpa")


class Access:
    def __init__(self):
        self.links: dict[str, float] = {}   # key -> when it expires

    def create_link(self, host: str, port: int) -> str:
        now = time.monotonic()
        self.links = {k: end for k, end in self.links.items() if end > now}
        key = secrets.token_urlsafe(24)
        self.links[key] = now + LINK_SECONDS
        return f"https://{host}:{port}/open?key={key}"

    def _valid(self, key: str) -> bool:
        return self.links.get(key, 0) > time.monotonic()

    async def open_link(self, req: web.Request) -> web.Response:
        """Swaps the key in the link for a cookie, so it doesn't stay in the address bar."""
        key = req.query.get("key", "")
        if not self._valid(key):
            raise HttpError(403, "This link has expired. Open it again from Home Assistant.")
        res = web.HTTPFound("/")   # the browser keeps the part after #
        res.set_cookie(COOKIE, key, max_age=LINK_SECONDS, httponly=True, secure=True, samesite="Strict")
        raise res

    def check(self, req: web.Request) -> None:
        if req.method not in ("GET", "HEAD") and req.headers.get("X-Upet") != "1":   # sent by another website
            raise HttpError(403, "Request blocked.")
        if not config.IN_HOME_ASSISTANT:
            self._check_host(req)
        elif self.through_home_assistant(req):
            if req.remote not in INGRESS:
                raise HttpError(403, "Open the litter box through Home Assistant.")
        elif req.path.startswith("/api/") and not self._valid(req.cookies.get(COOKIE, "")):
            raise HttpError(403, "This page has expired. Open it again from Home Assistant.")

    @staticmethod
    def through_home_assistant(req: web.Request) -> bool:
        return config.IN_HOME_ASSISTANT and req.transport.get_extra_info("sockname")[1] == config.WEB_PORT

    @staticmethod
    def _check_host(req: web.Request) -> None:
        """Rejects unknown names (DNS rebinding)."""
        host = re.sub(r":\d+$", "", req.headers.get("Host", "")).strip("[]").lower()
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if host != "localhost" and host not in config.HOST_NAMES and not host.endswith(LOCAL_NAMES):
                raise HttpError(403, "Unknown host name. Add it to UPET_HOST_NAMES to allow it.") from None
