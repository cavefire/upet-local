"""What the box notices."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity, BinarySensorEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UpetConfigEntry
from .entity import BoxEntity, add_entities


@dataclass(frozen=True, kw_only=True)
class Sensor(BinarySensorEntityDescription):
    value: Callable[[dict[str, Any]], bool]
    needs_box: bool = True


SENSORS = (
    Sensor(key="cat_inside", device_class=BinarySensorDeviceClass.OCCUPANCY, value=lambda b: b["cat_inside"]),
    Sensor(key="cat_near", device_class=BinarySensorDeviceClass.OCCUPANCY, value=lambda b: b["cat_near"]),
    Sensor(key="problem", device_class=BinarySensorDeviceClass.PROBLEM, value=lambda b: bool(b["problems"])),
    Sensor(key="online", device_class=BinarySensorDeviceClass.CONNECTIVITY, entity_category=EntityCategory.DIAGNOSTIC,
           value=lambda b: b["online"], needs_box=False),
    Sensor(key="bin_full", device_class=BinarySensorDeviceClass.PROBLEM,
           value=lambda b: b["bin"]["count"] >= b["bin"]["capacity"], needs_box=False),
)


async def async_setup_entry(hass: HomeAssistant, entry: UpetConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    add_entities(entry, async_add_entities, lambda sn: [BoxBinarySensor(entry.runtime_data, sn, d) for d in SENSORS])


class BoxBinarySensor(BoxEntity, BinarySensorEntity):
    entity_description: Sensor

    @property
    def needs_box(self) -> bool:
        return self.entity_description.needs_box

    @property
    def is_on(self) -> bool:
        return self.entity_description.value(self.box)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return {"details": self.box["problems"]} if self.entity_description.key == "problem" else None
