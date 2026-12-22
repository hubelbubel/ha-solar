"""Ältere Zählerstatistik an einen Zähler von Solar anhängen (Energie-Dashboard)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from functools import partial

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData
from homeassistant.components.recorder.statistics import (
    StatisticsRow,
    async_import_statistics,
    get_metadata,
    list_statistic_ids,
    statistics_during_period,
)
from homeassistant.components.recorder.tasks import SynchronizeTask
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import EnergyConverter

from .geraet.bilanz import Ausreisser, anhaengen, ausreisser

_ANFANG = datetime(2000, 1, 1, tzinfo=UTC)
KURZZEIT_TAGE = 30  # länger als die Aufbewahrung der 5-Minuten-Werte (10 Tage)
WARTEN_S = 300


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


async def async_anhaengen(
    hass: HomeAssistant, quelle: str, ziel: str, ab: datetime | None = None
) -> int:
    """Kopiert die Stunden von ``quelle`` vor den Anfang von ``ziel``; Rückgabe: Anzahl."""
    instance = get_instance(hass)
    await _async_warten(hass)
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
    neu = anhaengen(rows.get(quelle, []), rows.get(ziel, []), ab.timestamp() if ab else None)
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
    # Das Energie-Dashboard zeigt die Summe der allerersten Stunde als Verbrauch: bei 0 anfangen
    if erste := neu[0]["sum"]:
        instance.async_adjust_statistics(
            ziel, dt_util.utc_from_timestamp(neu[0]["start"]), -erste, unit
        )
    return len(neu)


class DatenbankBeschaeftigt(Exception):
    """Die Datenbank arbeitet noch frühere Aufträge ab."""


async def _async_warten(hass: HomeAssistant) -> None:
    """Warten, bis der Recorder alle Aufträge davor erledigt hat."""
    future: asyncio.Future[None] = hass.loop.create_future()
    get_instance(hass).queue_task(SynchronizeTask(future))
    try:
        async with asyncio.timeout(WARTEN_S):
            await future
    except TimeoutError as err:
        raise DatenbankBeschaeftigt from err


async def _async_reihe(
    hass: HomeAssistant, statistic_id: str, start: datetime, period: str
) -> list[StatisticsRow]:
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        None,
        {statistic_id},
        period,
        {"energy": "kWh"},
        {"sum", "state"},
    )
    return list(rows.get(statistic_id, []))


async def async_ausreisser(
    hass: HomeAssistant, statistic_id: str, max_pro_stunde: float
) -> list[Ausreisser]:
    """Stunden mit unmöglichem Zuwachs in einer Zählerstatistik (kWh)."""
    await _async_warten(hass)
    return ausreisser(await _async_reihe(hass, statistic_id, _ANFANG, "hour"), max_pro_stunde)


async def async_reparieren(hass: HomeAssistant, statistic_id: str, max_pro_stunde: float) -> int:
    """Summen korrigieren, in einem Rutsch; Rückgabe: Zahl der Stunden.

    Stunden vor dem Beginn der 5-Minuten-Werte werden mit richtiger Summe neu
    geschrieben, ab dort verschiebt eine Anpassung beide Tabellen gemeinsam (sonst
    springt die nächste Stunde aus den 5-Minuten-Werten zurück). Liest frisch, damit
    ein zweiter Lauf nichts doppelt korrigiert, und wartet am Ende auf die Datenbank.
    """
    instance = get_instance(hass)
    await _async_warten(hass)
    stunden = await _async_reihe(hass, statistic_id, _ANFANG, "hour")
    fehler = ausreisser(stunden, max_pro_stunde)
    if not fehler:
        return 0
    meta = await instance.async_add_executor_job(
        partial(get_metadata, hass, statistic_ids={statistic_id})
    )
    if statistic_id not in meta:
        return 0
    _meta_id, metadata = meta[statistic_id]
    unit = metadata.get("unit_of_measurement") or "kWh"
    umrechnen = EnergyConverter.converter_factory("kWh", unit)

    kurz = await _async_reihe(
        hass, statistic_id, dt_util.utcnow() - timedelta(days=KURZZEIT_TAGE), "5minute"
    )
    grenze = kurz[0]["start"] // 3600 * 3600 if kurz else float("inf")
    korrektur = {f.start: f.korrektur for f in fehler}
    neu: list[StatisticData] = []
    verschiebung = 0.0
    for row in stunden:
        if row["start"] >= grenze:
            break
        verschiebung += korrektur.get(row["start"], 0.0)
        summe, stand = row.get("sum"), row.get("state")
        if verschiebung and summe is not None:
            zeile: StatisticData = {
                "start": dt_util.utc_from_timestamp(row["start"]),
                "sum": umrechnen(round(summe + verschiebung, 3)),
            }
            if stand is not None:
                zeile["state"] = umrechnen(stand)
            neu.append(zeile)
    if neu:
        async_import_statistics(hass, metadata, neu)
    if verschiebung and grenze != float("inf"):
        instance.async_adjust_statistics(
            statistic_id, dt_util.utc_from_timestamp(grenze), verschiebung, "kWh"
        )
    for f in fehler:
        if f.start >= grenze:
            instance.async_adjust_statistics(
                statistic_id, dt_util.utc_from_timestamp(f.start), f.korrektur, "kWh"
            )
    await _async_warten(hass)
    return len(fehler)
