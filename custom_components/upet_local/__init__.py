"""Shows a litter box and its cats, connected through the UPET Local app."""
from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN
from .coordinator import UpetConfigEntry, UpetCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.IMAGE, Platform.NUMBER, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: UpetConfigEntry) -> bool:
    coordinator = entry.runtime_data = UpetCoordinator(hass, entry)
    await coordinator.start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: UpetConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.stop()
    return unloaded


async def async_remove_config_entry_device(hass: HomeAssistant, entry: UpetConfigEntry, device: dr.DeviceEntry) -> bool:
    """Only what the app no longer reports can be deleted by hand."""
    data = entry.runtime_data
    known = {data.box_id(sn) for sn in data.data["boxes"]} | {data.cat_id(cat) for cat in data.data["cats"]}
    return not any(domain == DOMAIN and name in known for domain, name in device.identifiers)
