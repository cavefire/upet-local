"""What all entities have in common."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import ChildDeviceInfo, DeviceInfo
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import UpetConfigEntry, UpetCoordinator


def moment(milliseconds: float | None) -> datetime | None:
    return datetime.fromtimestamp(milliseconds / 1000, UTC) if milliseconds else None


class BoxEntity(CoordinatorEntity[UpetCoordinator]):
    """needs_box: unavailable while the box is offline, because old readings would be misleading."""

    _attr_has_entity_name = True
    needs_box = False

    def __init__(self, coordinator: UpetCoordinator, sn: str, description: EntityDescription) -> None:
        super().__init__(coordinator)
        self.entity_description, self.sn = description, sn
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{coordinator.box_id(sn)}_{description.key}"
        self._attr_device_info = box_device(coordinator, sn)

    @property
    def box(self) -> dict[str, Any]:
        return self.coordinator.data["boxes"][self.sn]

    @property
    def available(self) -> bool:
        return super().available and self.sn in self.coordinator.data["boxes"] and (self.box["online"] or not self.needs_box)

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.sn in self.coordinator.data["boxes"]:
            super()._handle_coordinator_update()


class CatEntity(CoordinatorEntity[UpetCoordinator]):
    """The cats are parts of the first box."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: UpetCoordinator, cat: int, key: str) -> None:
        super().__init__(coordinator)
        self.cat_id = cat
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.cat_id(cat)}_{key}"
        registry = dr.async_get(coordinator.hass)
        box = registry.async_get_or_create(config_entry_id=coordinator.config_entry.entry_id,
                                           **box_device(coordinator, next(iter(coordinator.data["boxes"]))).as_dict())
        self._attr_device_info = ChildDeviceInfo(identifiers={(DOMAIN, coordinator.cat_id(cat))}, name=self.cat["name"],
                                                 parent_device_id=box.id)

    @property
    def cat(self) -> dict[str, Any]:
        return self.coordinator.data["cats"][self.cat_id]

    @property
    def available(self) -> bool:
        return super().available and self.cat_id in self.coordinator.data["cats"]

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.cat_id in self.coordinator.data["cats"]:
            super()._handle_coordinator_update()


def box_device(coordinator: UpetCoordinator, sn: str) -> DeviceInfo:
    box = coordinator.data["boxes"][sn]
    return DeviceInfo(identifiers={(DOMAIN, coordinator.box_id(sn))}, name=box["name"], manufacturer="UBTECH", model="C10",
                      serial_number=sn, sw_version=box["version"] or None)


@callback
def add_entities(entry: UpetConfigEntry, add: AddConfigEntryEntitiesCallback,
                 for_box: Callable[[str], Iterable[Entity]] = lambda sn: (),
                 for_cat: Callable[[int], Iterable[Entity]] = lambda cat: ()) -> None:
    """Adds the entities of every box and cat, now and whenever a new one shows up."""
    coordinator, known = entry.runtime_data, set()

    @callback
    def update() -> None:
        if not coordinator.last_update_success:
            return
        boxes = coordinator.data["boxes"]
        now = {("box", sn) for sn in boxes} | ({("cat", cat) for cat in coordinator.data["cats"]} if boxes else set())
        new = sorted(now - known)
        known.intersection_update(now)   # a cat that comes back gets its entities again
        known.update(new)
        if entities := [e for kind, name in new for e in (for_box(name) if kind == "box" else for_cat(name))]:
            add(entities)

    update()
    entry.async_on_unload(coordinator.async_add_listener(update))
