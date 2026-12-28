"""The photo of a cat."""
from __future__ import annotations

import base64

from homeassistant.components.image import Image, ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import UpetConfigEntry, UpetCoordinator
from .entity import CatEntity, add_entities


async def async_setup_entry(hass: HomeAssistant, entry: UpetConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    add_entities(entry, async_add_entities, for_cat=lambda cat: [CatPhoto(hass, entry.runtime_data, cat)])


class CatPhoto(CatEntity, ImageEntity):
    """Unavailable as long as the cat has no photo."""

    def __init__(self, hass: HomeAssistant, coordinator: UpetCoordinator, cat: int) -> None:
        CatEntity.__init__(self, coordinator, cat, "photo")
        ImageEntity.__init__(self, hass)
        self._cached_photo: Image | None = None
        self._note_photo()

    @property
    def available(self) -> bool:
        return super().available and self.cat["photo"]

    @callback
    def _note_photo(self) -> None:
        if self.cat["photo"] and not self._attr_image_last_updated:
            self._attr_image_last_updated = dt_util.utcnow()

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.cat_id in self.coordinator.data["cats"]:
            self._note_photo()
        super()._handle_coordinator_update()

    async def async_image(self) -> bytes | None:
        if not self._cached_photo:
            photo = await self.coordinator.send("photo", cat=self.cat_id)
            self._cached_photo = Image(photo["type"], base64.b64decode(photo["content"]))
        self._attr_content_type = self._cached_photo.content_type
        return self._cached_photo.content
