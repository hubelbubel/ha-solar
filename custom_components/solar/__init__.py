"""Azzurro Solar: Wechselrichter, Tigo-Optimierer, Bilanz und Ersparnis in einem Panel."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.modbus import async_get_unit
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType
from modbus_connection import ModbusTcpParams

from .const import (
    CONF_HOST,
    CONF_PORT,
    CONF_UNIT_ID,
    DEFAULT_PORT,
    DEFAULT_UNIT_ID,
    DOMAIN,
    ENT_FROM_AZZURRO,
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL,
    STATIC_URL,
    VERSION,
)
from .coordinator import SolarConfigEntry, SolarCoordinator, azzurro_unique_id
from .migration import async_check_issues
from .websocket_api import async_register

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Stellt Panel-Dateien und WebSocket-Befehle bereit."""
    async_register(hass)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), True)]
    )
    # Karten für Dashboards: kleine Datei, die das Panel erst bei Bedarf nachlädt
    frontend.add_extra_js_url(hass, f"{STATIC_URL}/solar-karten.js?v={VERSION}")
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SolarConfigEntry) -> bool:
    """Startet Lesen und Bewertung und zeigt das Panel in der Seitenleiste."""
    unit = None
    if host := entry.data.get(CONF_HOST):
        params = ModbusTcpParams(host=host, port=int(entry.data.get(CONF_PORT, DEFAULT_PORT)))
        try:
            unit = async_get_unit(
                hass, entry, params, int(entry.data.get(CONF_UNIT_ID, DEFAULT_UNIT_ID))
            )
        except HomeAssistantError as err:
            raise ConfigEntryNotReady(str(err)) from err
    coordinator = SolarCoordinator(hass, entry, unit)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name="solar-panel",
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        module_url=f"{STATIC_URL}/solar-panel.js?v={VERSION}",
        require_admin=False,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_sync_entities(hass, entry)
    # Die Bilanz neu rechnen, jetzt mit den eigenen Zählern als Quelle
    coordinator.request_bilanz()
    await coordinator.async_request_refresh()

    @callback
    def _check(_hass: HomeAssistant) -> None:
        async_check_issues(hass, entry)

    # Erst nach dem Start ist klar, ob die Modbus-YAML noch Werte liefert
    entry.async_on_unload(async_at_started(hass, _check))
    return True


@callback
def async_sync_entities(hass: HomeAssistant, entry: SolarConfigEntry) -> None:
    """Liest Solar selbst per Modbus, zeigen die Felder der Einrichtung auf die eigenen Entitäten.

    Das Panel und die Übersicht „Zuhause“ lesen die Felder. Was noch auf den Umzug wartet,
    behält den bisherigen Eintrag.
    """
    if not entry.data.get(CONF_HOST):
        return
    registry = er.async_get(hass)
    data = dict(entry.data)
    for field, key in ENT_FROM_AZZURRO.items():
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, azzurro_unique_id(entry.entry_id, key)
        )
        if entity_id is None:
            continue
        reg_entry = registry.async_get(entity_id)
        if reg_entry is not None and reg_entry.disabled_by is not None:
            data.pop(field, None)
        else:
            data[field] = entity_id
    if data != dict(entry.data):
        hass.config_entries.async_update_entry(entry, data=data)


async def async_unload_entry(hass: HomeAssistant, entry: SolarConfigEntry) -> bool:
    """Nimmt Panel und Entitäten weg."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        frontend.async_remove_panel(hass, PANEL_URL)
        await entry.runtime_data.async_zaehler_sichern()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: SolarConfigEntry) -> None:
    """Löscht die gespeicherte Anordnung mit der Integration."""
    coordinator = SolarCoordinator(hass, entry)
    await coordinator.store.async_remove()
    await coordinator.zaehler_store.async_remove()
