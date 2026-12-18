"""Solar: Wechselrichter und Tigo-Optimierer in einem Panel."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PANEL_ICON, PANEL_TITLE, PANEL_URL, STATIC_URL, VERSION
from .coordinator import SolarConfigEntry, SolarCoordinator
from .websocket_api import async_register

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Stellt Panel-Dateien und WebSocket-Befehle bereit."""
    async_register(hass)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), True)]
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SolarConfigEntry) -> bool:
    """Startet die Bewertung und zeigt das Panel in der Seitenleiste."""
    coordinator = SolarCoordinator(hass, entry)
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
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SolarConfigEntry) -> bool:
    """Nimmt Panel und Entitäten weg."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        frontend.async_remove_panel(hass, PANEL_URL)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: SolarConfigEntry) -> None:
    """Löscht die gespeicherte Anordnung mit der Integration."""
    await SolarCoordinator(hass, entry).store.async_remove()
