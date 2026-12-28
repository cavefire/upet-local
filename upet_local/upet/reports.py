"""What the web interface and Home Assistant show about boxes and cats."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

from .events import IS_CLEANING, IS_VISIT, JOBS_DONE, kind
from .hub import WORK_STATES, Hub, blocker, problems


class Reports:
    def __init__(self, hub: Hub):
        self.hub, self.store = hub, hub.store

    def _midnight(self, days_ago: int = 0) -> int:
        start = self.store.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days_ago)
        return int(start.timestamp() * 1000)

    @staticmethod
    def _week_ago() -> int:
        return int((time.time() - 7 * 86400) * 1000)

    def boxes(self) -> list[dict]:
        return [self._box(b) for b in self.store.boxes()]

    def _box(self, b: dict) -> dict:
        sn, live = b["sn"], self.hub.get(b["sn"])
        s = live.state
        visits = self.store.one(f"SELECT MAX(ts) last, COUNT(CASE WHEN ts>=? THEN 1 END) n FROM events WHERE sn=? AND {IS_VISIT}",
                                b["bin_reset_at"], sn)
        cleaned = self.store.one(f"SELECT MAX(ts) last FROM events WHERE sn=? AND {IS_CLEANING}", sn)
        return {
            "sn": sn, "name": b["name"], "version": b["version"], "online": live.online,
            "last_seen": b["last_seen"] * 1000, "login_at": live.login_at * 1000,
            "mode": self.hub.mode(sn),
            "state": ("idle" if s["mode"] == 0 else WORK_STATES.get(s["state"], "unknown")) if s else None,
            "cat_inside": bool(s and s["toilet"] == 1), "cat_near": bool(s and s["foreign"] == 1),
            "blocker": blocker(s), "problems": problems(s), "raw": s,
            "config": b["config"], "sync_pending": self.hub.pending(sn),
            "bin": {"count": visits["n"], "capacity": b["config"]["bin_capacity"], "since": b["bin_reset_at"]},
            "last_visit": visits["last"], "last_cleaned": cleaned["last"]}

    def cats(self) -> list[dict]:
        photos = {p["cat_id"] for p in self.store.rows("SELECT cat_id FROM photos")}
        midnight, week, mine = self._midnight(), self._week_ago(), f"FROM events WHERE cat_id=? AND {IS_VISIT}"
        out = []
        for c in self.store.cats():
            last = self.store.one(f"SELECT ts, weight, duration {mine} ORDER BY ts DESC LIMIT 1", c["id"])
            today = self.store.one(f"SELECT COUNT(*) n {mine} AND ts>=?", c["id"], midnight)
            recent = self.store.one(f"SELECT COUNT(*) n, AVG(NULLIF(weight,0)) weight {mine} AND ts>=?", c["id"], week)
            out.append({**c, "follow": bool(c["follow"]), "photo": c["id"] in photos, "last": last, "today": today["n"],
                        "week_visits": recent["n"], "week_weight": recent["weight"]})
        return out

    def unknown_week(self) -> int:
        """Visits of the last 7 days that couldn't be matched to a cat."""
        return self.store.one(f"SELECT COUNT(*) n FROM events WHERE cat_id=0 AND {IS_VISIT} AND ts>=?", self._week_ago())["n"]

    def events(self, days: int, cat: str) -> list[dict]:
        rows = self.store.rows("SELECT * FROM events WHERE ts>=? AND (?='' OR cat_id=?) ORDER BY ts DESC LIMIT 50000",
                               self._midnight(days - 1), cat, cat)
        return [{**r, "kind": kind(r), "job": JOBS_DONE.get(r["event_type"])} for r in rows]

    def months(self, cid: int) -> list[dict]:
        """Totals per month: from the official cloud up to the import, and from the visits stored here."""
        zone, own = self.store.zone(), {}
        saved = {m["month"]: m for m in self.store.rows("SELECT * FROM months WHERE cat_id=?", cid)}
        for e in self.store.rows(f"SELECT ts,weight,duration FROM events WHERE cat_id=? AND {IS_VISIT}", cid):
            own.setdefault(datetime.fromtimestamp(e["ts"] / 1000, zone).strftime("%Y-%m"), []).append({**e, "visits": 1})
        out = []
        for month in sorted({*own, *saved}):
            parts, official = own.get(month, []), saved.get(month)
            if official:
                later = [e for e in parts if e["ts"] > official["as_of"]]
                if official["visits"] + len(later) > len(parts):
                    parts = [official, *later]
            out.append({"month": month, "visits": sum(p["visits"] for p in parts),
                        "weight": average(parts, "weight"), "duration": average(parts, "duration")})
        return out


def average(parts: list[dict], key: str) -> float | None:
    """Weighted by the visits each part stands for. Missing values are stored as 0."""
    known = [p for p in parts if p[key] > 0 and p["visits"]]
    return sum(p[key] * p["visits"] for p in known) / sum(p["visits"] for p in known) if known else None
