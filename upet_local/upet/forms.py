"""Checks everything that is entered or sent from outside before it is saved."""
from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class Invalid(ValueError):
    """Carries a message for the user."""


def number(data: dict, key: str, low: float, high: float) -> float:
    v = data.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
        raise Invalid(f"{key.replace('_', ' ').capitalize()} must be between {low:g} and {high:g}.")
    return v


def flag(data: dict, key: str) -> bool:
    if not isinstance(data.get(key), bool):
        raise Invalid(f"{key} must be true or false.")
    return data[key]


def text(data: dict, key: str, limit: int, required: bool = False) -> str:
    v = data.get(key, "")
    if not isinstance(v, str) or len(v.strip()) > limit or (required and not v.strip()):
        raise Invalid(f"{key.capitalize()} must be 1 to {limit} characters." if required
                      else f"{key.capitalize()} can have up to {limit} characters.")
    return v.strip()


def clock(data: dict, key: str) -> str:
    v = data.get(key)
    if not isinstance(v, str) or not TIME.fullmatch(v):
        raise Invalid("Enter times as HH:MM.")
    return v


def period(data: dict) -> dict:
    return {"on": flag(data, "on"), "start": clock(data, "start"), "end": clock(data, "end")}


def schedule(items: list) -> list[dict]:
    times = [{"on": flag(t, "on"), "time": clock(t, "time")} for t in items if isinstance(t, dict)]
    if len({t["time"] for t in times}) != len(items):
        raise Invalid("Each cleaning time can be used only once.")
    return sorted(times, key=lambda t: t["time"])


def box_settings(old: dict, data: dict) -> dict:
    """The complete settings of a box after the change."""
    new = dict(old)
    for key, value in data.items():
        if key in ("auto_clean", "child_lock", "shake_mode"):
            new[key] = flag(data, key)
        elif key == "clean_delay_min":
            new[key] = int(number(data, key, 1, 60))
        elif key == "bin_capacity":
            new[key] = int(number(data, key, 1, 500))
        elif key in ("quiet", "light_off") and isinstance(value, dict):
            new[key] = period(value)
        elif key == "schedule" and isinstance(value, list) and len(value) <= 10:
            new[key] = schedule(value)
        else:
            raise Invalid(f"Unknown setting: {key}")
    return new


def cat(data: dict) -> dict:
    birthday = data.get("birthday", "")
    if birthday:
        try:
            datetime.strptime(birthday, "%Y-%m-%d")
        except (TypeError, ValueError):
            raise Invalid("Enter the birthday as a date.") from None
    return {"name": text(data, "name", 24, True), "weight": round(number(data, "weight", 0.5, 20), 2),
            "follow": int(flag(data, "follow")), "birthday": birthday or "", "notes": text(data, "notes", 500)}


def account(data: dict, regions) -> dict:
    """The sign-in to the manufacturer's cloud."""
    region, country, password = data.get("region"), data.get("country", ""), data.get("password")
    if region not in regions:
        raise Invalid("Choose the region of your account.")
    if not isinstance(country, str) or not re.fullmatch(r"([A-Z]{2})?", country):
        raise Invalid("Enter the country as two letters, for example DE.")
    if not isinstance(password, str) or not 1 <= len(password) <= 200:
        raise Invalid("Enter your password.")
    return {"region": region, "account": text(data, "account", 200, True), "password": password, "country": country}


def timezone(data: dict) -> str:
    name = data.get("timezone")
    try:
        ZoneInfo(name)
    except Exception:
        raise Invalid("Unknown time zone.") from None
    return name
