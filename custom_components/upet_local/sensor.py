"""Status, times and counts of the box, and the last visit of each cat."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.const import UnitOfMass, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UpetConfigEntry
from .entity import BoxEntity, CatEntity, add_entities, moment

JOBS = {"clean": "cleaning", "flatten": "flattening", "empty": "emptying", "reset": "returning"}


def status(box: dict[str, Any]) -> str | None:
    if not box["state"] or box["state"] == "unknown":
        return None
    if box["mode"] == "idle" or box["state"] in ("paused", "blocked"):
        return "idle" if box["mode"] == "idle" else box["state"]
    return JOBS.get(box["mode"])


@dataclass(frozen=True, kw_only=True)
class Sensor(SensorEntityDescription):
    """value: takes the box or the cat."""

    value: Callable[[dict[str, Any]], Any]
    needs_box: bool = False


BOX = (
    Sensor(key="status", device_class=SensorDeviceClass.ENUM, options=["idle", *JOBS.values(), "paused", "blocked"],
           value=status, needs_box=True),
    Sensor(key="last_cleaned", device_class=SensorDeviceClass.TIMESTAMP, value=lambda b: moment(b["last_cleaned"])),
    Sensor(key="last_visit", device_class=SensorDeviceClass.TIMESTAMP, value=lambda b: moment(b["last_visit"])),
    Sensor(key="bin_visits", state_class=SensorStateClass.MEASUREMENT, value=lambda b: b["bin"]["count"]),
)
CAT = (
    Sensor(key="weight", device_class=SensorDeviceClass.WEIGHT, native_unit_of_measurement=UnitOfMass.KILOGRAMS,
           state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=2,
           value=lambda c: (c["last"] or {}).get("weight") or c["weight"]),
    Sensor(key="visits_today", state_class=SensorStateClass.TOTAL_INCREASING, value=lambda c: c["today"]),
    Sensor(key="last_visit", device_class=SensorDeviceClass.TIMESTAMP, value=lambda c: moment((c["last"] or {}).get("ts"))),
    Sensor(key="duration", device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.SECONDS,
           state_class=SensorStateClass.MEASUREMENT, value=lambda c: (c["last"] or {}).get("duration") or None),
)


async def async_setup_entry(hass: HomeAssistant, entry: UpetConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    c = entry.runtime_data
    add_entities(entry, async_add_entities, lambda sn: [BoxSensor(c, sn, d) for d in BOX], lambda cat: [CatSensor(c, cat, d) for d in CAT])


class BoxSensor(BoxEntity, SensorEntity):
    entity_description: Sensor

    @property
    def needs_box(self) -> bool:
        return self.entity_description.needs_box

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.box)


class CatSensor(CatEntity, SensorEntity):
    entity_description: Sensor

    def __init__(self, coordinator, cat: int, description: Sensor) -> None:
        super().__init__(coordinator, cat, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self.cat)
