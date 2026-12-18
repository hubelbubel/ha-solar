"""Liest alle 30 s die Optimierer und den Wechselrichter aus Home Assistant und bewertet sie."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    DOMAIN,
    ENERGY_HUB_STORE,
    ENT_INV_STATUS,
    ENTITY_KEYS,
    SCAN_INTERVAL,
    SETTING_KEYS,
    STORE_KEY,
    STORE_VERSION,
    TIGO_DOMAIN,
)
from .geraet.anlage import Lage, Paneel, Status, inverter_status, lage
from .geraet.tigo import RegistryEntity, build_layout

_LOGGER = logging.getLogger(__name__)

type SolarConfigEntry = ConfigEntry[SolarCoordinator]

_GAP = ("", "unknown", "unavailable", "none")


@dataclass
class Daten:
    """Ergebnis einer Runde."""

    layout: dict[str, Any] = field(default_factory=dict)
    lage: Lage = field(default_factory=Lage)
    status: Status | None = None


def _number(state: str | None, unit: str | None = None) -> float | None:
    if state is None or state.lower() in _GAP:
        return None
    try:
        value = float(state)
    except ValueError:
        return None
    factor = {"kw": 1000.0, "mw": 1e6}.get((unit or "").lower(), 1.0)
    return value * factor


class SolarCoordinator(DataUpdateCoordinator[Daten]):
    """Fasst Wechselrichter und Optimierer zusammen; merkt sich die Anordnung der Kacheln."""

    config_entry: SolarConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SolarConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL
        )
        self.store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, STORE_KEY)
        self.grid: dict[str, list[int]] = {}
        self.grid_from_energy_hub = False

    @property
    def entities(self) -> dict[str, str]:
        """Gewählte Entitäten des Wechselrichters, nur die belegten."""
        conf = {**self.config_entry.data, **self.config_entry.options}
        return {key: conf[key] for key in ENTITY_KEYS if conf.get(key)}

    @property
    def settings(self) -> dict[str, str]:
        conf = {**self.config_entry.data, **self.config_entry.options}
        return {key: str(conf.get(key) or "") for key in SETTING_KEYS}

    async def _async_setup(self) -> None:
        stored = await self.store.async_load()
        if stored is None:
            # Erster Start: die Anordnung aus dem Energy Hub übernehmen, falls es sie gibt
            self.grid = await self.hass.async_add_executor_job(
                _energy_hub_grid, Path(self.hass.config.path(".storage", ENERGY_HUB_STORE))
            )
            self.grid_from_energy_hub = bool(self.grid)
            await self.store.async_save({"grid": self.grid})
        else:
            self.grid = _valid_grid(stored.get("grid"))

    async def async_set_grid(self, grid: dict[str, list[int]]) -> None:
        """Plätze der Optimierer im Raster speichern; leer = keine Anordnung."""
        self.grid = _valid_grid(grid)
        await self.store.async_save({"grid": self.grid})

    def layout(self) -> dict[str, Any]:
        """Optimierer mit String und Entitäten aus dem Entitätsregister."""
        entries = [
            (entry.entry_id, dict(entry.options))
            for entry in self.hass.config_entries.async_entries(TIGO_DOMAIN)
        ]
        registry = er.async_get(self.hass)
        entities = [
            RegistryEntity(
                entity_id=ent.entity_id,
                unique_id=str(ent.unique_id),
                config_entry_id=ent.config_entry_id or "",
                disabled=ent.disabled_by is not None,
            )
            for ent in registry.entities.values()
            if ent.platform == TIGO_DOMAIN and ent.entity_id.startswith("sensor.")
        ]
        return {"found": bool(entries), **build_layout(entries, entities)}

    def _power(self, entity_id: str | None) -> float | None:
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None:
            return None
        return _number(state.state, state.attributes.get("unit_of_measurement"))

    async def _async_update_data(self) -> Daten:
        layout = self.layout()
        paneele = [
            Paneel(p["label"], p["string"], self._power(p["entities"].get("power")))
            for p in layout["panels"]
        ]
        status_id = self.entities.get(ENT_INV_STATUS)
        status_state = self.hass.states.get(status_id) if status_id else None
        return Daten(
            layout=layout,
            lage=lage(paneele),
            status=inverter_status(status_state.state if status_state else None),
        )


def _valid_grid(grid: Any) -> dict[str, list[int]]:
    if not isinstance(grid, dict):
        return {}
    out: dict[str, list[int]] = {}
    for label, cell in grid.items():
        if (
            isinstance(cell, (list, tuple))
            and len(cell) == 2
            and all(isinstance(x, int) and 0 <= x <= 99 for x in cell)
        ):
            out[str(label)] = [int(cell[0]), int(cell[1])]
    return out


def _energy_hub_grid(path: Path) -> dict[str, list[int]]:
    """Anordnung aus der Speicherdatei des Energy Hub; leer, wenn es sie nicht gibt."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    data = raw.get("data") if isinstance(raw, dict) else None
    return _valid_grid(data.get("pv_grid") if isinstance(data, dict) else None)
