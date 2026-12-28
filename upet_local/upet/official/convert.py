"""Translates the cloud's data into our formats. Nothing in it can be relied on, so odd values are left out."""
from __future__ import annotations

import re
import time
from datetime import datetime

IMAGES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"GIF8", "image/gif"))
RECORDS = ((0, "visits"), (1, "device_events"))   # message type -> our name for the list


def num(value, default: float = 0.0) -> float:
    try:
        n = float(value)
    except (TypeError, ValueError):
        return default
    return n if abs(n) < 1e15 else default   # also turns NaN and infinity into the default


def rows(value) -> list[dict]:
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def millis(value) -> int:
    n = num(value)
    return int(n if n > 1e11 else n * 1000)


def image_type(data: bytes) -> str | None:
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((t for magic, t in IMAGES if data.startswith(magic)), None)


# -- cats --------------------------------------------------------------------
def cat_id(cat: dict) -> int:
    return int(num(cat.get("catInfoId")))


def cat_name(cat: dict) -> str:
    return (str(cat.get("nickname") or "").strip() or "Cat")[:24]


def birthday(value) -> str:
    try:
        if isinstance(value, (int, float)) and value:
            value = datetime.fromtimestamp(millis(value) / 1000).strftime("%Y-%m-%d")
        return datetime.strptime(str(value)[:10].replace("/", "-"), "%Y-%m-%d").strftime("%Y-%m-%d")
    except (ValueError, OverflowError, OSError):
        return ""


def breed(cat: dict) -> str:
    details = cat.get("catBreed")
    name = (details.get("breed") if isinstance(details, dict) else None) or cat.get("breed")   # the latter can be just an ID
    return str(name or "").strip()[:80]


def weight(cat: dict, events: list[dict]) -> float | None:
    """The weight in the profile, or else the one of the latest visit."""
    seen = [e["weight"] for e in sorted(events, key=lambda e: -e["ts"]) if e["cat_id"] == cat_id(cat) and e["weight"]]
    w = num(cat.get("weight")) or num(cat.get("baseWeight")) or (seen[0] if seen else 0)
    return round(min(20, max(.5, w)), 2) if w else None


def months(detail: dict) -> list[dict]:
    """Monthly totals of a cat."""
    out = []
    for r in rows((detail.get("statistics") or {}).get("year statistics")):
        month, visits = str(r.get("dateVal")), int(num(r.get("number")))
        if visits > 0 and re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
            out.append({"month": month, "visits": visits, "weight": max(0.0, num(r.get("weight"))),
                        "duration": max(0.0, num(r.get("costTime")))})
    return out


# -- boxes -------------------------------------------------------------------
def events(box: dict) -> list[dict]:
    limit, out = time.time() * 1000 + 300_000, []
    for kind, name in RECORDS:
        for r in box[name]:
            ts, event_type = millis(r.get("eventTime")), int(num(r.get("eventType"), -1))
            if 1e12 < ts < limit and event_type >= 0:
                out.append({"ts": ts, "type": kind, "event_type": event_type, "cat_id": cat_id(r),
                            "duration": max(0, int(num(r.get("costTime")))), "weight": max(0.0, num(r.get("weight")))})
    return out


def period(value) -> dict | None:
    p = rows(value)[:1]
    if not p:
        return None
    start = clock(p[0].get("startTimeHour"), p[0].get("startTimeMinute"))
    end = clock(p[0].get("endTimeHour"), p[0].get("endTimeMinute"))
    return {"on": num(p[0].get("openSwitch")) == 1, "start": start, "end": end} if start and end else None


def clock(hour, minute) -> str | None:
    h, m = int(num(hour, -1)), int(num(minute, -1))
    return f"{h:02d}:{m:02d}" if 0 <= h < 24 and 0 <= m < 60 else None


def settings(box: dict) -> dict:
    cfg, use, out = box["config"], box["waste bin"], {}
    for ours, theirs in (("auto_clean", "sensorSwitch"), ("child_lock", "controlBoardSwitch"), ("shake_mode", "litterType")):
        if cfg.get(theirs) in (0, 1):
            out[ours] = cfg[theirs] == 1
    if num(cfg.get("lazyTime")) >= 60:
        out["clean_delay_min"] = min(60, round(num(cfg["lazyTime"]) / 60))
    for ours, theirs in (("quiet", "disturbTimeConfigList"), ("light_off", "lightTimeConfigList")):
        if p := period(cfg.get(theirs)):
            out[ours] = p
    if isinstance(cfg.get("taskConfigList"), list):
        times: dict[str, bool] = {}
        for t in rows(cfg["taskConfigList"]):
            if at := clock(t.get("timeHour"), t.get("timeMinute")):
                times[at] = times.get(at, False) or num(t.get("openSwitch")) == 1
        out["schedule"] = [{"on": on, "time": at} for at, on in sorted(times.items())][:10]
    full = num(use.get("boxFullAlert")) or num(use.get("boxFullMax"))
    if 1 <= full <= 500:
        out["bin_capacity"] = int(full)
    return out


def bin_reset_at(box: dict) -> int | None:
    reset = millis(box["waste bin"].get("boxUseTimesResetTime"))
    return reset if 1e12 < reset < time.time() * 1000 else None
