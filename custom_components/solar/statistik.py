"""Ältere Zählerstatistik an einen Zähler von Solar anhängen (Energie-Dashboard)."""

from __future__ import annotations

from datetime import UTC, datetime
from functools import partial

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    get_metadata,
    list_statistic_ids,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .geraet.bilanz import anhaengen

_ANFANG = datetime(2000, 1, 1, tzinfo=UTC)


async def async_kandidaten(hass: HomeAssistant, ziel: str) -> list[str]:
    """Statistiken in Energie-Einheiten mit Summe, außer dem Ziel."""
    rows = await get_instance(hass).async_add_executor_job(
        partial(list_statistic_ids, hass, statistic_type="sum")
    )
    return sorted(
        r["statistic_id"]
        for r in rows
        if r.get("unit_class") == "energy" and r["statistic_id"] != ziel
    )


async def async_anhaengen(hass: HomeAssistant, quelle: str, ziel: str) -> int:
    """Kopiert die Stunden von ``quelle`` vor den Anfang von ``ziel``; Rückgabe: Anzahl."""
    instance = get_instance(hass)
    meta = await instance.async_add_executor_job(partial(get_metadata, hass, statistic_ids={ziel}))
    if ziel not in meta:
        return 0
    _meta_id, metadata = meta[ziel]
    # beide Reihen in der Einheit des Ziels
    unit = metadata.get("unit_of_measurement") or "kWh"
    rows = await instance.async_add_executor_job(
        statistics_during_period,
        hass,
        _ANFANG,
        None,
        {quelle, ziel},
        "hour",
        {"energy": unit},
        {"sum", "state"},
    )
    neu = anhaengen(rows.get(quelle, []), rows.get(ziel, []))
    if not neu:
        return 0
    async_import_statistics(
        hass,
        metadata,
        [
            {
                "start": dt_util.utc_from_timestamp(r["start"]),
                "sum": r["sum"],
                "state": r["state"],
            }
            for r in neu
        ],
    )
    return len(neu)
