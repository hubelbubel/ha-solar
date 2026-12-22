"""Diagnose-Download: Auswahl, Optimierer, Werte des Wechselrichters, Bilanz und Bewertung."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_HOST, VERSION
from .coordinator import SolarConfigEntry
from .migration import altlasten

TO_REDACT = {CONF_HOST}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SolarConfigEntry
) -> dict[str, Any]:
    """Adresse des Wechselrichters geschwärzt, sonst Entitäts-IDs und Werte."""
    coordinator = entry.runtime_data
    data = coordinator.data
    ids = list(coordinator.entities.values()) + [
        ent for p in data.layout.get("panels", []) for ent in p["entities"].values()
    ]
    ids += [coordinator.conf[k] for k in ("ent_grid_import_total", "ent_grid_export_total")
            if coordinator.conf.get(k)]  # fmt: skip
    states = {}
    for entity_id in ids:
        state = hass.states.get(entity_id)
        if state is not None:
            states[entity_id] = [state.state, state.attributes.get("unit_of_measurement")]
    ersparnis = data.ersparnis
    return {
        "version": VERSION,
        "data": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "entities": coordinator.entities,
        "settings": coordinator.settings,
        "grid": coordinator.grid,
        "layout": data.layout,
        "lage": asdict(data.lage),
        "status": asdict(data.status) if data.status else None,
        "modbus": {"ok": data.modbus_ok, "werte": data.werte},
        "quellen_bilanz": coordinator.sources(),
        "ersatz_ohne_statistik": coordinator.ersatz,
        "herkunft": coordinator.herkunft(),
        "bilanz": data.bilanz,
        "ersparnis": asdict(ersparnis) if ersparnis else None,
        "umzug_offen": [asdict(a) for a in altlasten(hass, entry)],
        "states": states,
    }
