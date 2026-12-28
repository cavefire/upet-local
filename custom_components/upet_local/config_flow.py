"""Setup: by hand with the address and key from the app, or by itself when the app runs in Home Assistant."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_RECONFIGURE, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .client import CannotConnect, Unsupported, WrongKey
from .const import CONF_KEY, DEFAULT_PORT, DOMAIN
from .coordinator import connect

FORM = vol.Schema({
    vol.Required(CONF_HOST): str,
    vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(vol.Coerce(int), vol.Range(1, 65535)),
    vol.Required(CONF_KEY): str,
})


class UpetConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: dict[str, Any] = {}

    async def _check(self, data: dict[str, Any]) -> str | None:
        """Returns what is wrong. Otherwise the flow knows which server it is about."""
        try:
            client = await connect(self.hass, data)
        except WrongKey:
            return "wrong_key"
        except CannotConnect:
            return "cannot_connect"
        except Unsupported:
            return "unsupported"
        await client.close()
        await self.async_set_unique_id(client.state["server_id"])
        return None

    async def _form(self, step: str, data: dict[str, Any] | None, defaults: Mapping[str, Any] | None = None) -> ConfigFlowResult:
        errors = {}
        if data is not None:
            if problem := await self._check(data):
                errors["base"] = problem
            elif self.source in (SOURCE_REAUTH, SOURCE_RECONFIGURE):
                entry = self._get_reauth_entry() if self.source == SOURCE_REAUTH else self._get_reconfigure_entry()
                self._abort_if_unique_id_mismatch(reason="other_server")
                return self.async_update_reload_and_abort(entry, data=data)
            else:
                self._abort_if_unique_id_configured(updates=data)
                return self.async_create_entry(title="UPET Local", data=data)
        return self.async_show_form(step_id=step, errors=errors, data_schema=self.add_suggested_values_to_schema(FORM, data or defaults))

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._form("user", user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        return await self._form("reconfigure", user_input, {k: v for k, v in entry.data.items() if k != CONF_KEY})

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        return await self._form("reauth_confirm", user_input, {k: v for k, v in entry.data.items() if k != CONF_KEY})

    async def async_step_hassio(self, discovery_info: HassioServiceInfo) -> ConfigFlowResult:
        """The app announces itself at every start, also with a new key."""
        self._found = {k: discovery_info.config[k] for k in (CONF_HOST, CONF_PORT, CONF_KEY)}
        if problem := await self._check(self._found):
            return self.async_abort(reason=problem)
        self._abort_if_unique_id_configured(updates=self._found)
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            self._set_confirm_only()
            return self.async_show_form(step_id="hassio_confirm")
        return self.async_create_entry(title="UPET Local", data=self._found)
