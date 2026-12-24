"""Diagnose-Download: Optimierer, Wechselrichter mit Rohwerten, Bilanz, Ertrag und Bewertung."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import TIGO_DOMAIN, VERSION
from .coordinator import SolarConfigEntry
from .diagnose import async_diagnose
from .geraet.azzurro import read_raw
from .hausbild import fuer_panel
from .migration import altlasten


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SolarConfigEntry
) -> dict[str, Any]:
    """Alles für Fragen zu Werten, Bilanz und Ersparnis; die Adresse ist geschwärzt."""

    async def rohwerte() -> dict[int, int] | None:
        unit = entry.runtime_data.unit
        return None if unit is None else await read_raw(unit.read_holding_registers)

    def quellen() -> list[str]:
        coordinator = entry.runtime_data
        paneele = coordinator.data.layout.get("panels", [])
        return [
            *coordinator.entities.values(),
            *coordinator.sources().values(),
            *fuer_panel(hass, entry.options)["entitaeten"].values(),
            # Leistung zuerst, damit ihr Verlauf für alle Paneele dabei ist
            *(ent for p in paneele for key, ent in p["entities"].items() if key == "power"),
            *(ent for p in paneele for ent in p["entities"].values()),
        ]

    return await async_diagnose(
        hass,
        entry,
        VERSION,
        {
            "entities": lambda: entry.runtime_data.entities,
            "settings": lambda: entry.runtime_data.settings,
            "flaeche": lambda: entry.runtime_data.flaeche,
            "hausbild": lambda: fuer_panel(hass, entry.options),
            "grid": lambda: entry.runtime_data.grid,
            "layout": lambda: entry.runtime_data.data.layout,
            "tigo": lambda: [
                {"zustand": e.state, "options": dict(e.options)}
                for e in hass.config_entries.async_entries(TIGO_DOMAIN)
            ],
            "lage": lambda: entry.runtime_data.data.lage,
            "status": lambda: entry.runtime_data.data.status,
            "modbus": lambda: {
                "ok": entry.runtime_data.data.modbus_ok,
                "werte": entry.runtime_data.data.werte,
            },
            "modbus_rohwerte": rohwerte,
            "quellen_bilanz": lambda: entry.runtime_data.sources(),  # noqa: PLW0108
            "ersatz_ohne_statistik": lambda: entry.runtime_data.ersatz,
            "herkunft": lambda: entry.runtime_data.herkunft(),  # noqa: PLW0108
            "bilanz": lambda: entry.runtime_data.data.bilanz,
            "ersparnis": lambda: entry.runtime_data.data.ersparnis,
            "ertrag": lambda: entry.runtime_data.async_ertrag(),  # noqa: PLW0108
            "umzug_offen": lambda: altlasten(hass, entry),
        },
        quellen=quellen,
        protokoll=("modbus", TIGO_DOMAIN),
    )
