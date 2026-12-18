"""Diagnose-Download: Auswahl, Optimierer, aktuelle Werte und Bewertung."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .const import VERSION
from .coordinator import SolarConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SolarConfigEntry
) -> dict[str, Any]:
    """Keine Zugangsdaten im Eintrag: nur Entitäts-IDs und Werte."""
    coordinator = entry.runtime_data
    data = coordinator.data
    ids = list(coordinator.entities.values()) + [
        ent for p in data.layout.get("panels", []) for ent in p["entities"].values()
    ]
    states = {}
    for entity_id in ids:
        state = hass.states.get(entity_id)
        if state is not None:
            states[entity_id] = [state.state, state.attributes.get("unit_of_measurement")]
    return {
        "version": VERSION,
        "entities": coordinator.entities,
        "settings": coordinator.settings,
        "grid": coordinator.grid,
        "layout": data.layout,
        "lage": asdict(data.lage),
        "status": asdict(data.status) if data.status else None,
        "states": states,
    }
