"""Starts everything: Mosquitto, the replacement cloud for the box, and the web interface."""
import asyncio
import contextlib
import logging
import secrets
import signal
import ssl

from aiohttp import web

from . import broker, config, network
from .cloud import Cloud
from .hub import Hub
from .link import PATH, Link
from .reports import Reports
from .store import Store
from .webapi import WebApi

log = logging.getLogger("upet")
COPY_SECONDS = 3600


async def keep_copies(store: Store) -> None:
    """Keeps a clean copy of the database next to it, for whatever backs up the data folder."""
    while True:
        try:
            store.save_copy(config.DATA / "upet-copy.db")
            count = store.one("SELECT (SELECT COUNT(*) FROM events) e, (SELECT COUNT(*) FROM cats) c")
            log.info("database copy saved: %s events, %s cats", count["e"], count["c"])
        except Exception:
            log.exception("saving the database copy failed")
        await asyncio.sleep(COPY_SECONDS)


async def serve(app: web.Application, *ports: tuple[int, ssl.SSLContext | None]) -> web.AppRunner:
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=1)
    await runner.setup()
    for port, tls in ports:
        await web.TCPSite(runner, "0.0.0.0", port, ssl_context=tls).start()
    return runner


async def main() -> None:
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, asyncio.current_task().cancel)
    passwords = broker.prepare()
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(config.BROKER_FILES / "server.crt", config.BROKER_FILES / "server.key")
    instance = secrets.token_hex(8)
    hub = Hub(Store(config.DATA / "upet.db"), passwords["server"])
    reports = Reports(hub)
    link = Link(hub, reports, config.BROKER_FILES / "server.crt")
    web_api = WebApi(hub, reports, link, await network.detect(), instance)
    box_app = Cloud(hub, passwords["box"], instance).app()
    box_app.router.add_get(PATH, link.connect)
    box_app.on_shutdown.append(link.close)
    runners = [await serve(box_app, (config.BOX_PORT, tls)),
               await serve(web_api.app(), (config.WEB_PORT, None), (config.WEB_TLS_PORT, tls))]
    await link.announce()
    log.info("version %s is ready", config.VERSION)
    try:
        async with asyncio.TaskGroup() as group:
            for job in (broker.run(), hub.bus.run(), hub.housekeeping(), keep_copies(hub.store)):
                group.create_task(job)
    finally:
        for runner in runners:
            await runner.cleanup()
        hub.store.db.close()
        log.info("stopped")


if __name__ == "__main__":
    logging.basicConfig(level=config.LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    with contextlib.suppress(asyncio.CancelledError, KeyboardInterrupt):
        asyncio.run(main())
