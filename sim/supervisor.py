"""Tests: the parts of Home Assistant's Supervisor the app uses, and its proxy in front of the web interface."""
import asyncio

import aiohttp
from aiohttp import web

APP = "http://haapp:8099"
PREFIX = "/api/hassio_ingress/some-session"
found = []


def ok(data):
    return web.json_response({"result": "ok", "data": data})


async def announced(req):
    found.append(await req.json())
    return ok({"uuid": "1"})


async def proxy(req):
    headers = {k: v for k, v in req.headers.items() if k.lower() not in ("host", "content-length", "transfer-encoding")}
    async with (aiohttp.ClientSession(auto_decompress=False) as session,
                session.request(req.method, f"{APP}/{req.match_info['path']}", params=req.query, data=await req.read(),
                                headers={**headers, "X-Ingress-Path": PREFIX}) as answer):
        res = web.StreamResponse(status=answer.status, headers={
            k: v for k, v in answer.headers.items() if k.lower() not in ("transfer-encoding", "content-length")})
        await res.prepare(req)
        async for part in answer.content.iter_any():
            await res.write(part)
        return res


@web.middleware
async def authorized(req, handler):
    if req.path.startswith(PREFIX) or req.path == "/found":
        return await handler(req)
    if req.headers.get("Authorization") != "Bearer simulated-token":
        raise web.HTTPUnauthorized
    return await handler(req)


async def main():
    app = web.Application(middlewares=[authorized], client_max_size=2 ** 28)
    app.router.add_get("/addons/self/info", lambda _: async_ok(
        {"hostname": "haapp", "network": {"8443/tcp": 8443, "8444/tcp": 8444, "21000/tcp": 21000}}))
    app.router.add_get("/network/info", lambda _: async_ok({"interfaces": [
        {"primary": False, "ipv4": {"address": ["10.9.9.9/24"]}}, {"primary": True, "ipv4": {"address": ["192.168.1.30/24"]}}]}))
    app.router.add_post("/discovery", announced)
    app.router.add_get("/found", lambda _: async_ok(found))
    app.router.add_route("*", PREFIX + "/{path:.*}", proxy)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", 80).start()
    await asyncio.Event().wait()


async def async_ok(data):
    return ok(data)


asyncio.run(main())
