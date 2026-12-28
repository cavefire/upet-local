"""How long the box waits after a visit before it cleans."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UpetConfigEntry
from .entity import BoxEntity, add_entities

DELAY = NumberEntityDescription(key="clean_delay_min", entity_category=EntityCategory.CONFIG, native_min_value=1, native_max_value=60,
                                native_step=1, native_unit_of_measurement=UnitOfTime.MINUTES, mode=NumberMode.BOX)


async def async_setup_entry(hass: HomeAssistant, entry: UpetConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    add_entities(entry, async_add_entities, lambda sn: [BoxNumber(entry.runtime_data, sn, DELAY)])


class BoxNumber(BoxEntity, NumberEntity):
    @property
    def native_value(self) -> int:
        return self.box["config"][self.entity_description.key]

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.send("settings", sn=self.sn, change={self.entity_description.key: int(value)})
