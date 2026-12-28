"""Jobs of the box. Emptying all of the litter is left out on purpose: one tap or automation would be enough."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UpetConfigEntry
from .entity import BoxEntity, add_entities

JOBS = ("clean", "flatten", "pause", "resume")   # also the names of the commands


async def async_setup_entry(hass: HomeAssistant, entry: UpetConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    add_entities(entry, async_add_entities, lambda sn: [
        BoxButton(entry.runtime_data, sn, ButtonEntityDescription(key=key)) for key in (*JOBS, "bin_emptied")])


class BoxButton(BoxEntity, ButtonEntity):
    @property
    def needs_box(self) -> bool:
        return self.entity_description.key in JOBS

    async def async_press(self) -> None:
        await self.coordinator.send(self.entity_description.key, sn=self.sn)
