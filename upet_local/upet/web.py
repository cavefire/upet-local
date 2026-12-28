"""Shared by both web servers: JSON replies and readable errors."""
from __future__ import annotations

import json
import logging

from aiohttp import web

log = logging.getLogger("upet.web")


class HttpError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def reply(data, status: int = 200) -> web.Response:
    # Compact on purpose: the firmware looks for the literal text `"expireAt":` + digits.
    return web.Response(status=status, content_type="application/json", charset="UTF-8",
                        body=json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode())


async def read_json(req: web.Request) -> dict:
    try:
        data = json.loads(await req.read() or b"{}")
    except ValueError:
        raise HttpError(400, "The request isn't valid JSON.") from None
    if not isinstance(data, dict):
        raise HttpError(400, "Expected a JSON object.")
    return data


@web.middleware
async def errors(req: web.Request, handler) -> web.StreamResponse:
    try:
        return await handler(req)
    except HttpError as err:
        return reply({"error": err.message}, err.status)
    except web.HTTPRedirection:
        raise
    except web.HTTPException as err:
        return reply({"error": f"{err.reason}."}, err.status)
    except ConnectionError:   # the other side hung up
        raise
    except Exception:
        log.exception("request failed: %s %s", req.method, req.path)
        return reply({"error": "Something went wrong on the server."}, 500)
