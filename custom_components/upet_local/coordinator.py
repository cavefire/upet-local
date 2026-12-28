"""Keeps the connection to the app, and passes on what it reports."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .client import CannotConnect, Client, CommandFailed, Unsupported, WrongKey
from .const import CONF_KEY, DOMAIN

_LOGGER = logging.getLogger(__name__)
type UpetConfigEntry = ConfigEntry[UpetCoordinator]


async def connect(hass: HomeAssistant, data: dict[str, Any]) -> Client:
    return await Client.connect(async_get_clientsession(hass), data[CONF_HOST], data[CONF_PORT], data[CONF_KEY])


class UpetCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """The data is the app's last state message, with boxes by serial number and cats by ID."""

    config_entry: UpetConfigEntry

    def __init__(self, hass: HomeAssistant, entry: UpetConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=None)
        self.client: Client | None = None

    async def start(self) -> None:
        try:
            self.client = await connect(self.hass, dict(self.config_entry.data))
        except WrongKey as err:
            raise ConfigEntryAuthFailed from err
        except (CannotConnect, Unsupported) as err:
            raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="cannot_connect") from err
        self._receive(self.client.state)
        self.config_entry.async_create_background_task(self.hass, self._run(), "upet_local connection")

    async def stop(self) -> None:
        if self.client:
            await self.client.close()

    async def _run(self) -> None:
        wait = 1
        while True:
            if self.client:
                try:
                    await self.client.listen(self._receive)
                except (ValueError, KeyError, TypeError):
                    _LOGGER.exception("The app sent something unexpected")
                self.client = None
                self.async_set_update_error(CannotConnect("the connection was lost"))
            await asyncio.sleep(wait)
            try:
                self.client = await connect(self.hass, dict(self.config_entry.data))
            except WrongKey:
                self.config_entry.async_start_reauth(self.hass)
                return   # setting up again with the new key starts a new coordinator
            except (CannotConnect, Unsupported):
                wait = min(wait * 2, 60)
                continue
            wait = 1
            self._receive(self.client.state)

    @callback
    def _receive(self, state: dict[str, Any]) -> None:
        data = {**state, "boxes": {b["sn"]: b for b in state["boxes"]}, "cats": {c["id"]: c for c in state["cats"]}}
        self.async_set_updated_data(data)
        self._update_devices()

    def box_id(self, sn: str) -> str:
        return f"{self.data['server_id']}_{sn}"

    def cat_id(self, cat: int) -> str:
        return f"{self.data['server_id']}_cat_{cat}"

    def _update_devices(self) -> None:
        """Entities create their devices. Here they follow new names and disappear with the box or cat."""
        names = {(DOMAIN, self.box_id(sn)): b["name"] for sn, b in self.data["boxes"].items()}
        names |= {(DOMAIN, self.cat_id(cat)): c["name"] for cat, c in self.data["cats"].items()}
        registry, entry_id = dr.async_get(self.hass), self.config_entry.entry_id
        boxes, cats = dr.async_entries_for_config_entry(registry, entry_id), dr.async_child_entries_for_config_entry(registry, entry_id)
        for device in (*boxes, *cats):
            name = next((names[i] for i in device.identifiers if i in names), None)
            if not name:
                registry.async_remove_device(device.id)
                if device in boxes and self.data["boxes"]:   # the cats were part of it, and move to another box
                    self.hass.config_entries.async_schedule_reload(entry_id)
            elif name != device.name:
                (registry.async_update_device if device in boxes else registry.async_update_child_device)(device.id, name=name)

    async def send(self, command: str, **values: Any) -> Any:
        if not self.client:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_connected")
        try:
            return await self.client.send(command, **values)
        except CommandFailed as err:
            raise HomeAssistantError(str(err)) from err
