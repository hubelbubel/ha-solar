"""WebSocket-Schnittstelle für das Panel."""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
import probatio

from .const import DOMAIN, VERSION
from .coordinator import SolarCoordinator
from .hausbild import fuer_panel


def _coordinator(hass: HomeAssistant) -> SolarCoordinator | None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    return entries[0].runtime_data if entries else None


@callback
def async_register(hass: HomeAssistant) -> None:
    """Meldet die Befehle an."""
    websocket_api.async_register_command(hass, ws_config)
    websocket_api.async_register_command(hass, ws_layout)
    websocket_api.async_register_command(hass, ws_set_grid)
    websocket_api.async_register_command(hass, ws_ertrag)


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/ertrag"})
@websocket_api.async_response
async def ws_ertrag(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Amortisation, Prognose und Ersparnis je Monat."""
    coordinator = _coordinator(hass)
    if coordinator is None:
        connection.send_error(msg["id"], "not_loaded", "Solar ist nicht geladen.")
        return
    connection.send_result(msg["id"], await coordinator.async_ertrag())


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/config"})
@callback
def ws_config(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Gewählte Entitäten, Zuordnung der Strings und Version."""
    coordinator = _coordinator(hass)
    if coordinator is None:
        connection.send_error(msg["id"], "not_loaded", "Solar ist nicht geladen.")
        return
    connection.send_result(
        msg["id"],
        {
            "version": VERSION,
            "entities": coordinator.entities,
            "settings": coordinator.settings,
            "herkunft": coordinator.herkunft(),
            "bilanz": coordinator.bilanz_entities(),
            "flaeche": coordinator.flaeche,
            "hausbild": fuer_panel(hass, coordinator.config_entry.options),
            "grid_from_energy_hub": coordinator.grid_from_energy_hub,
        },
    )


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/layout"})
@callback
def ws_layout(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Tigo-Optimierer mit String und Entitäten, dazu ihre Plätze im Raster."""
    coordinator = _coordinator(hass)
    if coordinator is None:
        connection.send_error(msg["id"], "not_loaded", "Solar ist nicht geladen.")
        return
    connection.send_result(msg["id"], {**coordinator.layout(), "grid": coordinator.grid})


_CELL = probatio.All(int, probatio.Range(min=0, max=99))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_grid",
        probatio.Required("grid"): probatio.All(
            {str: probatio.ExactSequence([_CELL, _CELL])}, probatio.Length(max=500)
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set_grid(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Plätze der Optimierer: {Label: [Zeile, Spalte]}, leer = keine Anordnung."""
    coordinator = _coordinator(hass)
    if coordinator is None:
        connection.send_error(msg["id"], "not_loaded", "Solar ist nicht geladen.")
        return
    await coordinator.async_set_grid(msg["grid"])
    connection.send_result(msg["id"])
