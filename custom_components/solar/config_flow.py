"""Einrichtung: Sensoren des Wechselrichters wählen, Tigo-Strings den MPPTs zuordnen.

Ist der Energy Hub eingerichtet, übernimmt das Formular dessen Auswahl; sonst schlägt es die
Namen einer Modbus-Konfiguration für ZCS Azzurro vor, soweit es die Entitäten gibt.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    TextSelector,
)
import probatio

from .const import (
    DOMAIN,
    ENERGY_HUB_DOMAIN,
    ENTITY_KEYS,
    INVERTER_FIELDS,
    SETTING_KEYS,
    SUGGESTIONS,
    TIGO_DOMAIN,
)

TITLE = "Solar"


def suggestions(hass: HomeAssistant) -> dict[str, str]:
    """Vorbelegung: Auswahl des Energy Hub, sonst vorhandene Azzurro-Entitäten."""
    hub = hass.config_entries.async_entries(ENERGY_HUB_DOMAIN)
    if hub:
        conf = {**hub[0].data, **hub[0].options}
        taken = {
            key: str(conf[key])
            for key in (*ENTITY_KEYS, *SETTING_KEYS)
            if conf.get(key) and (key in SETTING_KEYS or hass.states.get(str(conf[key])))
        }
        if any(key in taken for key in ENTITY_KEYS):
            return taken
    return {key: eid for key, eid in SUGGESTIONS.items() if hass.states.get(eid) is not None}


def _schema(defaults: Mapping[str, Any]) -> probatio.Schema:
    fields: dict[Any, Any] = {}
    # Ohne Filter nach Geräteklasse: Sensoren aus einer Modbus-YAML haben oft keine.
    config = EntitySelectorConfig(domain="sensor")
    for key, _device_class in INVERTER_FIELDS:
        default = defaults.get(key)
        marker = probatio.Optional(
            key, description={"suggested_value": default} if default else None
        )
        fields[marker] = EntitySelector(config)
    for key in SETTING_KEYS:
        default = defaults.get(key)
        fields[
            probatio.Optional(key, description={"suggested_value": default} if default else None)
        ] = TextSelector()
    return probatio.Schema(fields)


def _clean(user_input: Mapping[str, Any]) -> dict[str, str]:
    return {
        key: str(value).strip() for key, value in user_input.items() if value and str(value).strip()
    }


def _check(hass: HomeAssistant, data: Mapping[str, str]) -> str | None:
    """Fehlerschlüssel oder None. Es braucht einen Sensor des Wechselrichters oder tigo_rs485."""
    if any(key in data for key in ENTITY_KEYS):
        return None
    if hass.config_entries.async_entries(TIGO_DOMAIN):
        return None
    return "nothing_selected"


class SolarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Richtet die PV-Anlage ein; es gibt nur einen Eintrag."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            if error := _check(self.hass, data):
                errors["base"] = error
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=TITLE, data=data)
        defaults = _clean(user_input) if user_input is not None else suggestions(self.hass)
        return self.async_show_form(step_id="user", data_schema=_schema(defaults), errors=errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            if error := _check(self.hass, data):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(entry, data=data)
        defaults = _clean(user_input) if user_input is not None else dict(entry.data)
        return self.async_show_form(
            step_id="reconfigure", data_schema=_schema(defaults), errors=errors
        )
