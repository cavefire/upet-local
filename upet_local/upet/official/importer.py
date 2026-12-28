"""One import at a time: sign in and download, let the user look, then save."""
from __future__ import annotations

import asyncio
import io
import json
import logging
import secrets
import zipfile

from .. import config
from ..events import kind
from ..hub import CATS, CONFIG, Hub
from ..store import MAX_CATS, Store
from . import convert
from .client import ImportFailed, Official, Refused
from .download import Download

log = logging.getLogger("upet.official")
ARCHIVE = config.DATA / "official-export.zip"
COUNTED = {"visit": "visits", "cleaned": "cleanings", "other": "other"}


class Importer:
    def __init__(self, hub: Hub):
        self.hub, self.store = hub, hub.store
        self.task: asyncio.Task | None = None
        self.clear()

    def clear(self) -> None:
        if self.task:
            self.task.cancel()
        self.task: asyncio.Task | None = None
        self.found: Download | None = None
        self.status: dict = {"stage": "none"}

    def start(self, region: str, account: str, password: str, country: str) -> None:
        self.clear()
        self.status = {"stage": "loading", "text": "Signing in", "count": 0}
        self.task = asyncio.get_running_loop().create_task(self._run(Official(region), account, password, country))

    async def _run(self, cloud: Official, account: str, password: str, country: str) -> None:
        try:
            await cloud.login(account, password, country)
            del password
            self.found = await Download(cloud, self.status).run()
            self.status = {"stage": "ready", "id": secrets.token_hex(8), **self._summary(self.found)}
        except ImportFailed as err:
            self.status = {"stage": "error", "text": str(err)}
        except (Refused, OSError) as err:
            log.warning("import failed: %s", err)
            self.status = {"stage": "error", "text": "The manufacturer's cloud stopped answering. Nothing was changed. Try again later."}
        except Exception:
            log.exception("import failed")
            self.status = {"stage": "error", "text": "The import failed because of an unexpected answer. Nothing was changed."}

    def _match(self, cat: dict) -> int | None:
        """The local cat for an official one: from an earlier import, or with the same name."""
        cats = self.store.cats()
        known = self.store.get("official_cats", {}).get(str(cat.get("catInfoId")))
        if known in [c["id"] for c in cats]:
            return known
        name = str(cat.get("nickname") or "").strip().casefold()
        return next((c["id"] for c in cats if c["name"].casefold() == name), None)

    # -- what was found ----------------------------------------------------
    def _summary(self, found: Download) -> dict:
        boxes, everything = [], []
        for sn, box in found.raw["boxes"].items():
            events = convert.events(box)
            everything += events
            kinds, local = [kind(e) for e in events], self.store.box(sn)
            boxes.append({"sn": sn, "name": device_name(found, sn) or "Litter box",
                          "visits": kinds.count("visit"), "cleanings": kinds.count("cleaned"),
                          "first": min((e["ts"] for e in events), default=None), "settings": bool(convert.settings(box)),
                          "in_use": bool(local and local["last_seen"])})
        cats = [{"name": convert.cat_name(c), "weight": convert.weight(c, everything), "known": self._match(c) is not None,
                 "photo": convert.cat_id(c) in found.photos, "totals": totals(found, c)} for c in found.raw["cats"]]
        return {"boxes": boxes, "cats": cats, "missing": found.missing}

    # -- saving --------------------------------------------------------------
    def apply(self, run_id, with_settings: bool) -> dict:
        found = self.found
        if not found or self.status.get("id") != run_id:
            raise ImportFailed("This import is no longer available. Start again.")
        save_archive(found)
        events = {sn: convert.events(box) for sn, box in found.raw["boxes"].items()}
        with self.store.transaction():
            result, ids = self._save_cats(found, [e for list_ in events.values() for e in list_])
            result["months"] = save_months(self.store, found, ids)
            result.update(visits=0, cleanings=0, other=0, known=0)
            for sn, list_ in events.items():
                if not self.store.box(sn):
                    self.store.add_box(sn, secrets.token_urlsafe(18))
                for e in list_:
                    new = self.store.add_event(sn, {**e, "cat_id": ids.get(e["cat_id"], 0)})
                    result[COUNTED[kind(e)] if new else "known"] += 1
                if with_settings:
                    self._save_settings(found, sn)
        self.hub.invalidate(CATS)
        if with_settings:
            for sn in events:
                self.hub.invalidate(CONFIG, sn)
        self.clear()
        return result

    def _save_cats(self, found: Download, events: list[dict]) -> tuple[dict, dict[int, int]]:
        """Returns what was done, and the local ID for each official one."""
        ids, added, skipped = {}, 0, []
        for cat in found.raw["cats"]:
            cid, birthday, local = convert.cat_id(cat), convert.birthday(cat.get("birthday")), self._match(cat)
            if local is None or local in ids.values():   # two cats with the same name stay two cats
                if len(self.store.cats()) >= MAX_CATS:
                    skipped.append(convert.cat_name(cat))
                    continue
                breed = convert.breed(cat)
                local = self.store.add_cat(name=convert.cat_name(cat), weight=convert.weight(cat, events) or 4.0, follow=1,
                                           birthday=birthday, notes=f"Breed: {breed}" if breed else "")
                added += 1
            else:
                self.store.run("UPDATE cats SET birthday=? WHERE id=? AND birthday=''", birthday, local)
            ids[cid] = local
            if picture := found.photos.get(cid):
                self.store.run("INSERT OR IGNORE INTO photos VALUES (?,?,?)", local, convert.image_type(picture), picture)
        self.store.set("official_cats", {**self.store.get("official_cats", {}), **{str(k): v for k, v in ids.items()}})
        return {"cats": added, "skipped_cats": skipped}, ids

    def _save_settings(self, found: Download, sn: str) -> None:
        box, theirs = self.store.box(sn), found.raw["boxes"][sn]
        self.store.update_box(sn, config={**box["config"], **convert.settings(theirs)}, name=device_name(found, sn) or box["name"],
                              bin_reset_at=convert.bin_reset_at(theirs) or box["bin_reset_at"])


def device_name(found: Download, sn: str) -> str:
    device = next(d for d in found.raw["devices"] if str(d.get("serialNumber")) == sn)
    return str(device.get("deviceName") or "").strip()[:24]


def totals(found: Download, cat: dict) -> list[dict]:
    """Which totals the cloud has for a cat, and since when."""
    out = []
    for name, value in found.raw["cat_details"][str(convert.cat_id(cat))]["statistics"].items():
        if items := convert.rows(value):
            out.append({"period": name.split()[0], "count": len(items), "first": min(str(r.get("dateVal") or "") for r in items)[:20]})
    return out


def save_months(store: Store, found: Download, ids: dict[int, int]) -> int:
    """Stores the monthly totals. Never replaces a month by one with fewer visits."""
    count = 0
    for cid, local in ids.items():
        for m in convert.months(found.raw["cat_details"][str(cid)]):
            count += store.run(
                "INSERT INTO months VALUES (?,?,?,?,?,?) ON CONFLICT(cat_id,month) DO UPDATE SET visits=excluded.visits,"
                "weight=excluded.weight,duration=excluded.duration,as_of=excluded.as_of WHERE excluded.visits>=visits",
                local, m["month"], m["visits"], m["weight"], m["duration"], found.raw["downloaded_at"]).rowcount
    return count


def save_archive(found: Download) -> None:
    """Keeps everything as it came, including what this app doesn't show."""
    data = io.BytesIO()
    pictures = [*((c, "profile", p) for c, p in found.photos.items()),
                *((c, str(i), p) for i, (c, p) in enumerate(found.gallery, 1))]
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("official-data.json", json.dumps(found.raw, ensure_ascii=False, indent=1))
        for cid, name, picture in pictures:
            z.writestr(f"photos/cat-{cid}-{name}.{convert.image_type(picture).split('/')[1]}", picture)
    part = ARCHIVE.with_suffix(".part")
    part.write_bytes(data.getvalue())
    if ARCHIVE.exists():   # never lose an older copy, it may hold data the cloud no longer has
        ARCHIVE.rename(ARCHIVE.with_stem(f"{ARCHIVE.stem}-{int(ARCHIVE.stat().st_mtime)}"))
    part.rename(ARCHIVE)
