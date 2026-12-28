"""Collects everything the manufacturer's cloud still has about an account."""
from __future__ import annotations

import asyncio
import logging
import time

from .. import config
from .client import ImportFailed, Official, Refused
from .convert import RECORDS, cat_id, num, rows

log = logging.getLogger("upet.official")
MAX_PAGES = 3000
DAY_MS = 86_400_000
GAPS = (1, 7, 14, 30, 60, 90, 180, 365, 730)   # days to look further back after an empty page
PERIODS = {"day": 1, "week": 2, "year": 3}
TEXTS = {"visits": "Loading visits", "device_events": "Loading cleanings"}


class Download:
    """raw holds the answers as they came, including what this app doesn't show."""

    def __init__(self, cloud: Official, status: dict):
        self.cloud, self.status = cloud, status   # status is shown to the user while loading
        self.raw: dict = {"downloaded_at": int(time.time() * 1000), "boxes": {}, "cats": [], "cat_details": {}}
        self.photos: dict[int, bytes] = {}
        self.gallery: list[tuple[int, bytes]] = []
        self._missing: dict[str, None] = {}   # keeps the order, without duplicates

    @property
    def missing(self) -> list[str]:
        return list(self._missing)

    async def run(self) -> Download:
        self.status["text"] = "Loading cats"
        self.raw["cats"] = rows(await self.cloud.call("GET", "/catbox-server/web/cat/info"))
        self.raw["devices"] = rows(await self.cloud.call("GET", "/user-service-rest/v2/robot/common/device/list"))
        for device in self.raw["devices"]:
            if sn := str(device.get("serialNumber") or ""):
                await self._box(sn, device)
        for cat in self.raw["cats"]:
            await self._cat(cat)
        return self

    async def _optional(self, name: str, method: str, path: str, **args):
        """For data the import can do without. Whatever is missing is reported to the user."""
        try:
            return await self.cloud.call(method, path, **args)
        except (Refused, OSError) as err:
            log.info("%s not available: %s", name, err)
            self._missing[name] = None
            return None

    # -- boxes --------------------------------------------------------------
    async def _box(self, sn: str, device: dict) -> None:
        self.status["text"] = "Loading settings"
        try:
            cfg = await self.cloud.call("GET", "/catbox-server/box/config/allConfig", {"serialNumber": sn})
        except Refused as err:   # other products of the manufacturer are in the same list
            log.info("skipping a device that isn't a litter box: %s", err)
            self._missing[f"device {device.get('deviceName') or sn}"] = None
            return
        bin_use = await self._optional("waste bin", "GET", "/catbox-server/box/config/box-use-times", params={"serialNumber": sn})
        box = {"config": cfg if isinstance(cfg, dict) else {}, "waste bin": bin_use if isinstance(bin_use, dict) else {},
               "deodorizer": await self._optional("deodorizer", "GET", "/catbox-server/app/deodorant-block/status",
                                                  params={"serialNumber": sn}),
               "capabilities": await self._optional("capabilities", "GET", "/catbox-server/box/config/device/capabilities",
                                                    params={"sn": sn})}
        for kind, name in RECORDS:
            self.status["text"] = TEXTS[name]
            box[name], box[f"{name} reported"] = await self._records(sn, kind)
        self.raw["boxes"][sn] = box

    async def _records(self, sn: str, kind: int) -> tuple[list[dict], dict]:
        """Newest first. Each page ends where the next one begins. Also returns the counts the cloud reports."""
        out, seen, before, oldest, gaps, reported = [], set(), None, None, iter(GAPS), {}
        for _ in range(MAX_PAGES):
            body = {"serialNumber": sn, "messageType": kind, "size": 100}
            if before is not None:
                body["eventTime"] = before
            page = await self.cloud.call("POST", "/catbox-server/web/box/record/new", body=body)
            if not isinstance(page, dict):
                page = {}
            if before is None:
                reported = {k: page.get(k) for k in ("total", "pages", "size", "current")}
            new = []
            for r in rows(page.get("records")):
                key = r.get("recordId") or (r.get("eventTime"), r.get("eventType"), r.get("catInfoId"))
                if key not in seen:
                    seen.add(key)
                    new.append(r)
            out += new
            self.status["count"] += len(new)
            times = [int(num(r.get("eventTime"))) for r in new if num(r.get("eventTime")) > 0]
            if times and (oldest is None or min(times) < oldest):
                before = oldest = min(times)
                gaps = iter(GAPS)
            else:   # nothing older here: look further back, there may be more after a gap
                gap = next(gaps, None)
                if gap is None:
                    return out, reported
                before = (oldest or int(time.time() * 1000)) - gap * DAY_MS
            await asyncio.sleep(config.CLOUD_PAUSE)   # go easy on their server
        raise ImportFailed("The history is longer than expected, so the import stopped.")

    # -- cats ---------------------------------------------------------------
    async def _cat(self, cat: dict) -> None:
        cid = cat_id(cat)
        self.status["text"] = "Loading photos"
        if picture := await self.cloud.picture(cat.get("icon")):
            self.photos[cid] = picture
        elif cat.get("icon"):
            self._missing[f"photo of {cat.get('nickname')}"] = None
        images = await self._optional("images", "GET", "/catbox-server/web/cat/image", params={"catId": cid})
        for url in images if isinstance(images, list) else []:
            if picture := await self.cloud.picture(url):
                self.gallery.append((cid, picture))

        self.status["text"] = "Loading statistics"
        # The cloud keeps single visits only for a while. These totals can reach further back.
        statistics, averages = {}, {}
        for period, number in PERIODS.items():
            name = f"{period} statistics"
            statistics[name] = await self._optional(name, "POST", "/catbox-server/web/box/record/statistic",
                                                    body={"catInfoId": cid, "periodType": number})
            name = f"{period} averages"
            averages[name] = await self._optional(name, "GET", "/catbox-server/web/cat/report",
                                                  params={"catInfoId": cid, "type": number})
        self.raw["cat_details"][str(cid)] = {"images": images, "statistics": statistics, "averages": averages,
                                             "health": await self._health(cid)}

    async def _health(self, cid: int) -> list[dict]:
        out, start = [], 0
        for _ in range(200):
            page = await self._optional("health notes", "POST", "/catbox-server/web/cat/health/history",
                                        body={"catInfoId": cid, "limit": 50, "startId": start})
            items = rows(page.get("list")) if isinstance(page, dict) else []
            out += items
            following = int(num(page.get("nextStartId"))) if items else 0
            if not following or following == start:
                break
            start = following
        return out
