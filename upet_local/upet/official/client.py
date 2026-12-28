"""Signs in to the manufacturer's cloud and sends requests to it, the way the official app does.

Only reads: nothing is changed there except that signing in starts a new session.
The password is used for one sign-in and never stored or logged.
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import secrets
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import config
from .convert import image_type

log = logging.getLogger("upet.official")
# region -> (server, app ID the official app uses there)
REGIONS = {
    "eu": ("https://apis-eu.airrobo-home.com", "970010026"),
    "na": ("https://apis.airrobo-home.com", "970010016"),
    "asia": ("https://apis-jp.airrobo-home.com", "970010026"),
    "ru": ("https://apis-ru.airrobo-home.com", "970010026"),
}
PRODUCT = "97001"
USER_AGENT = "okhttp/4.10.0"
MAX_BODY = 8 * 1024 * 1024

WRONG_KIND = {1009, 2004, 2010, 2011, 2019, 2042}   # no such account of this type
WRONG_PASSWORD = {2002, 2006, 2014, 2342}
WRONG_KEY = {1003, 2013}


class ImportFailed(Exception):
    """Carries a message for the user."""


class Refused(Exception):
    def __init__(self, status: int, code):
        super().__init__(f"HTTP {status}, code {code}")
        self.status, self.code = status, code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):   # would pass the session on to another server
        return None


opener = urllib.request.build_opener(NoRedirect)


def md5(text: str) -> str:   # required by the manufacturer's protocol
    return hashlib.md5(text.encode(), usedforsecurity=False).hexdigest()


def fetch(req: urllib.request.Request) -> tuple[int, bytes]:
    try:
        with opener.open(req, timeout=25) as res:
            status, body = res.status, res.read(MAX_BODY + 1)
    except urllib.error.HTTPError as err:
        with err:
            status, body = err.code, err.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        raise OSError("reply too large")
    return status, body


def fetch_picture(url: str) -> bytes | None:
    """Downloads a cat picture. The address comes from the cloud, so local addresses are refused."""
    try:
        if config.CLOUD_URL:
            allowed = url.startswith(config.CLOUD_URL + "/")
        else:
            u = urllib.parse.urlsplit(url)
            allowed = u.scheme in ("http", "https") and all(
                ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(u.hostname, u.port or 443))
        if not allowed:
            return None
        status, data = fetch(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}))
        return data if status == 200 and image_type(data) else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


class Official:
    def __init__(self, region: str):
        server, self.app_id = REGIONS[region]
        self.base = config.CLOUD_URL or server
        self.key = config.CLOUD_KEY   # the cloud only answers requests signed with the official app's key
        self.device, self.token = secrets.token_hex(16), None

    def _call(self, method: str, path: str, params: dict | None, body: dict | None):
        stamp, nonce = str(int(time.time())), secrets.token_hex(5)
        headers = {
            "User-Agent": USER_AGENT, "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8", "X-UBT-Language": "en",
            "X-UBT-AppId": self.app_id, "X-UBT-DeviceId": self.device,
            "X-UBT-Sign": f"{md5(stamp + self.key + nonce + self.device)} {stamp} {nonce} v2"}
        if self.token:
            headers.update({"authorization": self.token, "product": PRODUCT})
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        status, raw = fetch(urllib.request.Request(
            url, method=method, headers=headers, data=None if body is None else json.dumps(body).encode()))
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        code = data.get("code") if isinstance(data, dict) else None
        if status != 200 or code not in (None, 0, 200):
            raise Refused(status, code)
        if data is None:
            raise OSError("reply isn't JSON")
        return data["data"] if isinstance(data, dict) and "code" in data else data

    async def call(self, method: str, path: str, params: dict | None = None, body: dict | None = None, tries: int = 3):
        for attempt in range(tries):
            try:
                return await asyncio.to_thread(self._call, method, path, params, body)
            except Refused as err:
                if err.status == 401 and self.token:
                    raise ImportFailed("The manufacturer's cloud ended the session. This happens when the official app "
                                       "signs in at the same time. Close the app and start again.") from None
                if err.status < 500 or attempt == tries - 1:
                    raise
            except OSError:
                if attempt == tries - 1:
                    raise
            await asyncio.sleep(1 + attempt)

    async def login(self, account: str, password: str, country: str) -> None:
        for kind in ((1, 0, 2) if "@" in account else (0, 1, 2)):
            try:
                data = await self.call("PUT", "/user-service-rest/v2/user/login", tries=1, body={
                    "account": account, "password": md5(password), "accountType": kind, "areaCode": country})
            except Refused as err:
                if err.code in WRONG_KIND:
                    continue
                if err.code in WRONG_PASSWORD:   # stop at once, so the account doesn't get locked
                    raise ImportFailed("The email address or password is wrong.") from None
                if err.code in WRONG_KEY:
                    raise ImportFailed("The manufacturer's cloud didn't accept the app key.") from None
                raise ImportFailed(f"The manufacturer's cloud refused the sign-in (HTTP {err.status}, code {err.code}).") from None
            except OSError:
                raise ImportFailed("The manufacturer's cloud can't be reached.") from None
            token = data.get("token") if isinstance(data, dict) else None
            if isinstance(token, dict) and isinstance(token.get("token"), str) and token["token"]:
                self.token = token["token"]
                return
            raise ImportFailed("The manufacturer's cloud sent an unexpected answer to the sign-in.")
        raise ImportFailed("No account with this email address was found in this region.")

    async def picture(self, url) -> bytes | None:
        """Cat pictures are in private storage. Like the official app, this asks the cloud for a temporary link."""
        if not url or not isinstance(url, str):
            return None
        if picture := await asyncio.to_thread(fetch_picture, url):
            return picture
        try:
            links = await self.call("GET", "/v2/file-service-rest/private/download",
                                    {"pName": "airpet", "validTime": 3600, "cloudType": 2, "urls": url})
        except (Refused, OSError) as err:
            log.info("no link for a photo: %s", err)
            return None
        if isinstance(links, dict):
            links = links.get("data")
        return await asyncio.to_thread(fetch_picture, links[0]) if isinstance(links, list) and links else None
