"""Settings of the box that are on or off."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UpetConfigEntry
from .entity import BoxEntity, add_entities

SWITCHES = tuple(SwitchEntityDescription(key=key, entity_category=EntityCategory.CONFIG) for key in ("auto_clean", "child_lock", "shake_mode"))


async def async_setup_entry(hass: HomeAssistant, entry: UpetConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    add_entities(entry, async_add_entities, lambda sn: [BoxSwitch(entry.runtime_data, sn, d) for d in SWITCHES])


class BoxSwitch(BoxEntity, SwitchEntity):
    @property
    def is_on(self) -> bool:
        return self.box["config"][self.entity_description.key]

    async def _set(self, on: bool) -> None:
        await self.coordinator.send("settings", sn=self.sn, change={self.entity_description.key: on})

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)
