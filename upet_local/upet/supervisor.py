"""Asks Home Assistant's Supervisor for what the user would otherwise have to enter."""
from __future__ import annotations

import logging

import aiohttp

from . import config

log = logging.getLogger("upet.supervisor")
URL = "http://supervisor"


async def _call(method: str, path: str, body: dict | None = None) -> dict:
    """Empty if the Supervisor doesn't have it."""
    headers = {"Authorization": f"Bearer {config.SUPERVISOR_TOKEN}"}
    try:
        async with (aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session,
                    session.request(method, URL + path, headers=headers, json=body) as res):
            answer = await res.json(content_type=None)
            if res.status != 200:
                log.warning("the Supervisor refused %s: %s", path, answer)
                return {}
            return answer.get("data") or {}
    except (aiohttp.ClientError, TimeoutError, ValueError, AttributeError) as err:
        log.warning("the Supervisor didn't answer %s: %s", path, err)
        return {}


async def ports() -> dict[str, int | None]:
    """Published ports by container port. The user can change them in Home Assistant."""
    return (await _call("GET", "/addons/self/info")).get("network") or {}


async def host_address() -> str:
    interfaces = (await _call("GET", "/network/info")).get("interfaces") or []
    for interface in sorted(interfaces, key=lambda i: not i.get("primary")):
        for address in (interface.get("ipv4") or {}).get("address") or []:
            return address.split("/")[0]
    return ""


async def hostname() -> str:
    """The name under which Home Assistant reaches this container."""
    return (await _call("GET", "/addons/self/info")).get("hostname") or ""


async def announce(connection: dict) -> None:
    """Makes Home Assistant offer to set up the component."""
    await _call("POST", "/discovery", {"service": "upet_local", "config": connection})
