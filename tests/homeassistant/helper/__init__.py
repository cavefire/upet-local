"""Tests only: announces the app the way the Supervisor does."""
from homeassistant.helpers.service_info.hassio import HassioServiceInfo


async def async_setup(hass, config):
    async def discover(call):
        await hass.config_entries.flow.async_init(
            "upet_local", context={"source": "hassio"}, data=HassioServiceInfo(dict(call.data), "UPET Local", "upet_local", "1"))
    hass.services.async_register("upet_test_helper", "discover", discover)
    return True
