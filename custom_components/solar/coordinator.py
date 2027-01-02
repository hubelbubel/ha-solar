"""Liest Wechselrichter (per Modbus oder aus Entitäten) und Optimierer, rechnet die Bilanz."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial
import json
import logging
import math
from pathlib import Path
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    list_statistic_ids,
    statistic_during_period,
    statistics_during_period,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from modbus_connection import ModbusError, ModbusUnit

from .const import (
    BILANZ_INTERVAL,
    CONF_HOST,
    DOMAIN,
    ENERGY_HUB_STORE,
    ENT_EXPORT_ENERGY_TOTAL,
    ENT_GRID_EXPORT,
    ENT_GRID_IMPORT,
    ENT_IMPORT_ENERGY_TOTAL,
    ENT_INV_STATUS,
    ENT_PV_ENERGY_TOTAL,
    ENTITY_KEYS,
    FLAECHE_NAME,
    OPT_AKKU_ENTLADEN,
    OPT_AKKU_LADEN,
    OPT_FLAECHE_NAME,
    OPT_FLAECHE_PANEELE,
    OPT_KOSTEN,
    OPT_KWP,
    OPT_PREISE,
    OPT_STARTWERT,
    OPT_WALLBOX,
    SCAN_INTERVAL,
    SETTING_KEYS,
    STORE_KEY,
    STORE_VERSION,
    TIGO_DOMAIN,
    ZAEHLER_STORE_KEY,
)
from .geraet import bilanz as b
from .geraet.anlage import Lage, Paneel, Status, inverter_status, lage
from .geraet.azzurro import REGISTERS, Zaehlerschutz, decode, read_raw
from .geraet.tigo import RegistryEntity, build_layout

_LOGGER = logging.getLogger(__name__)

type SolarConfigEntry = ConfigEntry[SolarCoordinator]

_GAP = ("", "unknown", "unavailable", "none")

# Mengen der Bilanz; die Einspeisung des Wechselrichters ist nur Ersatz für die Ersparnis
ERTRAG_CACHE = timedelta(hours=1)
QUELLEN = (b.ERZEUGUNG, b.NETZBEZUG, b.EINSPEISUNG)
EINSPEISUNG_WR = "einspeisung_wr"
BEZUG_WR = "bezug_wr"
ERSATZ = {b.EINSPEISUNG: EINSPEISUNG_WR, b.NETZBEZUG: BEZUG_WR}


def azzurro_unique_id(entry_id: str, key: str) -> str:
    return f"{entry_id}_azzurro_{key}"


@dataclass
class Daten:
    """Ergebnis einer Runde."""

    layout: dict[str, Any] = field(default_factory=dict)
    lage: Lage = field(default_factory=Lage)
    status: Status | None = None
    werte: dict[str, float | None] = field(default_factory=dict)
    """Werte des Wechselrichters per Modbus; leer ohne Modbus oder bei Lesefehler."""
    modbus_ok: bool | None = None
    """None: Solar liest nicht selbst per Modbus."""
    bilanz: dict[str, float | None] = field(default_factory=dict)
    """Schlüssel „menge_zeitraum“, etwa ``erzeugung_monat`` oder ``autarkie_heute``."""
    starts: dict[str, datetime] = field(default_factory=dict)
    ersparnis: b.Ersparnis | None = None


def _number(state: str | None, unit: str | None = None) -> float | None:
    if state is None or state.lower() in _GAP:
        return None
    try:
        value = float(state)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    factor = {"kw": 1000.0, "mw": 1e6, "wh": 0.001}.get((unit or "").lower(), 1.0)
    return value * factor


class SolarCoordinator(DataUpdateCoordinator[Daten]):
    """Fasst Wechselrichter und Optimierer zusammen; merkt sich die Anordnung der Kacheln."""

    config_entry: SolarConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: SolarConfigEntry, unit: ModbusUnit | None = None
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL
        )
        self.store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, STORE_KEY)
        self.grid: dict[str, list[int]] = {}
        self.grid_from_energy_hub = False
        self.unit = unit
        self._werte: dict[str, float | None] = {}
        self._modbus_failed = False
        self._schutz = Zaehlerschutz()
        self.zaehler_store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, ZAEHLER_STORE_KEY)
        self._speichern_steht_an = False
        self._monoton = b.Monoton()
        self._bilanz_at: datetime | None = None
        self._starts: dict[str, datetime] = {}
        self._basis: dict[tuple[str, str], float | None] = {}
        self._basis_total: dict[str, float | None] = {}
        self._ersparnis: b.Ersparnis | None = None
        self.ersatz: dict[str, str] = {}
        self.ersatz_grund: dict[str, str] = {}
        """Warum der Netzzähler nicht gilt: „fehlt“ (gibt es nicht) oder „ohne_statistik“."""
        self._ertrag: tuple[datetime, Any, list[dict[str, Any]], dict[str, Any]] | None = None

    @property
    def conf(self) -> dict[str, Any]:
        return {**self.config_entry.data, **self.config_entry.options}

    @property
    def modbus(self) -> bool:
        return self.unit is not None or bool(self.config_entry.data.get(CONF_HOST))

    @property
    def entities(self) -> dict[str, str]:
        """Gewählte Entitäten des Wechselrichters, nur die belegten.

        Liest Solar selbst per Modbus, stehen hier die eigenen Entitäten (siehe
        ``async_sync_entities`` in ``__init__``).
        """
        conf = self.conf
        return {key: conf[key] for key in ENTITY_KEYS if conf.get(key)}

    @property
    def settings(self) -> dict[str, str]:
        conf = self.conf
        return {key: str(conf.get(key) or "") for key in SETTING_KEYS}

    @property
    def flaeche(self) -> dict[str, Any]:
        """Zweite Dachfläche: Name und Labels ihrer Paneele; ohne Paneele gibt es keine."""
        conf = self.conf
        return {
            "name": str(conf.get(OPT_FLAECHE_NAME) or FLAECHE_NAME),
            "paneele": [str(label) for label in conf.get(OPT_FLAECHE_PANEELE) or []],
        }

    @property
    def preise(self) -> list[b.Preis]:
        try:
            return b.parse_preise(str(self.conf.get(OPT_PREISE) or ""))
        except ValueError:
            return []

    def own_entity_id(self, unique_id: str) -> str | None:
        return er.async_get(self.hass).async_get_entity_id("sensor", DOMAIN, unique_id)

    def sources(self) -> dict[str, str]:
        """Statistik-IDs der Gesamtzähler für die Bilanz.

        Hat ein gewählter Netzzähler keine Statistik (etwa ein Sensor ohne Einheit), gilt
        der Zähler des Wechselrichters (``self.ersatz``, alle 5 Minuten geprüft).
        """
        out = self._sources_gewaehlt()
        for quelle, ersatz in self.ersatz.items():
            out[quelle] = ersatz
        return out

    def _sources_gewaehlt(self) -> dict[str, str]:
        """Statistik-IDs wie gewählt, ohne Ersatz."""
        conf = self.conf
        entry_id = self.config_entry.entry_id
        out: dict[str, str | None] = {
            b.ERZEUGUNG: conf.get(ENT_PV_ENERGY_TOTAL),
            b.NETZBEZUG: conf.get(ENT_GRID_IMPORT),
            b.EINSPEISUNG: conf.get(ENT_GRID_EXPORT),
            EINSPEISUNG_WR: conf.get(ENT_EXPORT_ENERGY_TOTAL),
            BEZUG_WR: conf.get(ENT_IMPORT_ENERGY_TOTAL),
        }
        if self.modbus:
            for quelle, key in (
                (b.ERZEUGUNG, "erzeugung_gesamt"),
                (EINSPEISUNG_WR, "netzeinspeisung_gesamt"),
                (BEZUG_WR, "netzbezug_gesamt"),
            ):
                if own := self.own_entity_id(azzurro_unique_id(entry_id, key)):
                    out[quelle] = own
        return {k: str(v) for k, v in out.items() if v}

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
        self._schutz.laden(await self.zaehler_store.async_load() or {})

    def _zaehler_merken(self) -> None:
        """Schreibt spätestens nach 5 Minuten; weitere Aufrufe schieben das nicht hinaus."""
        if not self._speichern_steht_an:
            self._speichern_steht_an = True
            self.zaehler_store.async_delay_save(self._zaehler, 300)

    async def async_zaehler_sichern(self) -> None:
        """Beim Entladen gleich schreiben, sonst überschriebe der Rest später neuere Stände."""
        if self._speichern_steht_an:
            await self.zaehler_store.async_save(self._zaehler())

    def _zaehler(self) -> dict[str, Any]:
        self._speichern_steht_an = False
        return self._schutz.speicherbar()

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

    async def _async_read_modbus(self) -> bool:
        """Liest den Wechselrichter; Zähler nehmen nur plausible Werte an."""
        assert self.unit is not None
        try:
            raw = await read_raw(self.unit.read_holding_registers)
        except ModbusError as err:
            if not self._modbus_failed:
                _LOGGER.warning("Wechselrichter nicht lesbar: %s", err)
            self._modbus_failed = True
            self._werte = {}
            return False
        if self._modbus_failed:
            _LOGGER.info("Wechselrichter wieder lesbar")
        self._modbus_failed = False
        new = decode(raw)
        now = dt_util.now()
        for reg in REGISTERS:
            gelesen = new.get(reg.key)
            new[reg.key] = self._schutz(reg, gelesen, now)
            if new[reg.key] != gelesen:
                _LOGGER.debug("%s: %s verworfen, es gilt %s", reg.key, gelesen, new[reg.key])
        self._werte = new
        self._zaehler_merken()
        return True

    def _total(self, quelle: str, entity_id: str) -> float | None:
        """Aktueller Stand eines Gesamtzählers in kWh."""
        if quelle == b.ERZEUGUNG and self.unit is not None and not self._modbus_failed:
            return self._werte.get("erzeugung_gesamt")
        state = self.hass.states.get(entity_id)
        if state is None:
            return None
        return _number(state.state, state.attributes.get("unit_of_measurement"))

    async def _change(self, statistic_id: str, start: datetime, end: datetime) -> float | None:
        """Änderung eines Zählers in kWh laut Langzeitstatistik; None ohne Statistik."""
        result = await get_instance(self.hass).async_add_executor_job(
            statistic_during_period,
            self.hass,
            dt_util.as_utc(start),
            dt_util.as_utc(end),
            statistic_id,
            {"change"},
            {"energy": "kWh"},
        )
        if "change" not in result:
            return None
        return float(result["change"] or 0.0)

    async def _aenderung(self, statistic_id: str, start: datetime, end: datetime) -> float | None:
        """Wie ``_change``, aber None, wenn im Zeitraum keine Werte liegen.

        So greift bei der Einspeisung der nächste Zähler, wo der erste noch nicht lief.
        """
        result = await get_instance(self.hass).async_add_executor_job(
            statistic_during_period,
            self.hass,
            dt_util.as_utc(start),
            dt_util.as_utc(end),
            statistic_id,
            {"change"},
            {"energy": "kWh"},
        )
        change = result.get("change")
        return None if change is None else float(change)

    async def _async_pruefe_ersatz(self) -> None:
        """Netzzähler ohne Statistik durch den Zähler des Wechselrichters ersetzen."""
        gewaehlt = self._sources_gewaehlt()
        paare = {q: (gewaehlt.get(q), gewaehlt.get(wr)) for q, wr in ERSATZ.items()}
        ids = [sid for sid, _ in paare.values() if sid]
        grund = dict.fromkeys(await self._async_ohne_statistik(ids), "ohne_statistik")
        # Nach dem Umbenennen eines Zählers kann seine alte Statistik stehen bleiben, ohne Zuwachs
        grund.update((sid, "fehlt") for sid in ids if self._gibt_es_nicht(sid))
        ersatz = {q: wr for q, (sid, wr) in paare.items() if sid in grund and wr}
        if ersatz != self.ersatz:
            _LOGGER.info("Netzzähler nicht nutzbar, stattdessen Wechselrichter: %s", ersatz)
        self.ersatz = ersatz
        self.ersatz_grund = {q: grund[sid] for q, (sid, _) in paare.items() if sid in grund}

    def _gibt_es_nicht(self, entity_id: str) -> bool:
        """Entität weder mit Zustand noch im Register; erst nach dem Start zu beurteilen."""
        return (
            self.hass.state is CoreState.running
            and self.hass.states.get(entity_id) is None
            and er.async_get(self.hass).async_get(entity_id) is None
        )

    def herkunft(self) -> list[dict[str, Any]]:
        """Woher jede Menge der Bilanz gerade kommt, fürs Panel und die Attribute der Sensoren.

        ``quelle``: „wechselrichter“ oder „zaehler“ (ein gewählter eigener Zähler). ``ersatz``:
        Der gewählte Zähler (``gewaehlt``) ist nicht nutzbar (``grund``), der Wechselrichter gilt.
        """
        sources, gewaehlt = self.sources(), self._sources_gewaehlt()
        out: list[dict[str, Any]] = []
        for menge in QUELLEN:
            if not (sid := sources.get(menge)):
                continue
            wr = menge == b.ERZEUGUNG or sid == sources.get(ERSATZ[menge])
            out.append(
                {
                    "menge": menge,
                    "quelle": "wechselrichter" if wr else "zaehler",
                    "entity": sid,
                    "ersatz": menge in self.ersatz,
                    "gewaehlt": gewaehlt.get(menge),
                    "grund": self.ersatz_grund.get(menge),
                }
            )
        conf = self.conf
        for menge, key in (
            ("akku_laden", OPT_AKKU_LADEN),
            ("akku_entladen", OPT_AKKU_ENTLADEN),
            ("wallbox", OPT_WALLBOX),
        ):
            if sid := conf.get(key):
                out.append(
                    {
                        "menge": menge,
                        "quelle": "zaehler",
                        "entity": sid,
                        "ersatz": False,
                        "gewaehlt": sid,
                        "grund": "fehlt" if self._gibt_es_nicht(sid) else None,
                    }
                )
        return out

    def bilanz_entities(self) -> dict[str, str]:
        """Eigene Bilanzsensoren für heute: „einspeisung_heute“ → Entität."""
        entry_id = self.config_entry.entry_id
        mengen = (b.NETZBEZUG, b.EINSPEISUNG, b.VERBRAUCH)
        keys = [f"{m}_{b.HEUTE}" for m in mengen]
        return {k: e for k in keys if (e := self.own_entity_id(f"{entry_id}_{k}"))}

    async def _async_ohne_statistik(self, ids: list[str]) -> list[str]:
        """Gewählte Zähler, zu denen es keine Statistik mit Summe gibt."""
        rows = await get_instance(self.hass).async_add_executor_job(
            partial(list_statistic_ids, self.hass, statistic_ids=set(ids))
        )
        mit_summe = {r["statistic_id"] for r in rows if r.get("has_sum")}
        return [sid for sid in ids if sid not in mit_summe]

    async def _async_refresh_bilanz(self, now: datetime) -> None:
        """Holt die Mengen je Zeitraum aus der Statistik und rechnet die Ersparnis."""
        await self._async_pruefe_ersatz()
        sources = self.sources()
        starts = b.period_starts(now)
        basis: dict[tuple[str, str], float | None] = {}
        totals: dict[str, float | None] = {}
        for quelle in QUELLEN:
            if not (sid := sources.get(quelle)):
                continue
            totals[quelle] = self._total(quelle, sid)
            for period, start in starts.items():
                basis[(quelle, period)] = await self._change(sid, start, now)
        self._basis, self._basis_total, self._starts = basis, totals, starts
        self._bilanz_at = now
        self._ersparnis = await self._async_ersparnis(now, starts, sources)

    async def _async_ersparnis(
        self, now: datetime, starts: dict[str, datetime], sources: dict[str, str]
    ) -> b.Ersparnis | None:
        preise = self.preise
        erzeugung = sources.get(b.ERZEUGUNG)
        if not preise or not erzeugung:
            return None
        einspeisung = [s for s in (sources.get(b.EINSPEISUNG), sources.get(EINSPEISUNG_WR)) if s]
        conf = self.conf

        async def window(start: datetime | None) -> tuple[float, list[dict[str, float | str]]]:
            return await b.ersparnis_im_zeitraum(
                preise,
                start,
                now,
                self._aenderung,
                erzeugung=erzeugung,
                einspeisung=einspeisung,
            )

        heute, _ = await window(starts[b.HEUTE])
        jahr, _ = await window(starts[b.JAHR])
        gesamt, details = await window(None)
        letzte, _ = await window(now - timedelta(days=365))
        return b.Ersparnis(
            heute=heute,
            jahr=jahr,
            gesamt=round(gesamt + float(conf.get(OPT_STARTWERT) or 0), 2),
            letzte_365=letzte,
            kosten=float(conf.get(OPT_KOSTEN) or 0),
            details=details,
        )

    def _zusatz(self) -> b.Zusatz:
        conf, sources = self.conf, self.sources()
        return b.Zusatz(
            bezug=sources.get(b.NETZBEZUG),
            bezug_wr=sources.get(BEZUG_WR),
            akku_laden=conf.get(OPT_AKKU_LADEN) or None,
            akku_entladen=conf.get(OPT_AKKU_ENTLADEN) or None,
            wallbox=conf.get(OPT_WALLBOX) or None,
        )

    async def _async_wallbox_solar(
        self, preise: list[b.Preis], start: datetime, erzeugung: str, einspeisung: list[str]
    ) -> dict[str, tuple[float, float]]:
        """Solaranteil der Wallbox je Monat aus Stundenwerten."""
        z = self._zusatz()
        if not z.wallbox or not z.bezug:
            return {}
        ids = {
            "erzeugung": erzeugung,
            "einspeisung": einspeisung[0] if einspeisung else None,
            "bezug": z.bezug,
            "laden": z.akku_laden,
            "entladen": z.akku_entladen,
            "wallbox": z.wallbox,
        }
        wanted = {sid for sid in ids.values() if sid}
        rows = await get_instance(self.hass).async_add_executor_job(
            statistics_during_period,
            self.hass,
            dt_util.as_utc(start),
            None,
            wanted,
            "hour",
            {"energy": "kWh"},
            {"change"},
        )
        stunden: dict[float, dict[str, float | None]] = {}
        for key, sid in ids.items():
            for row in rows.get(sid or "", []):
                stunden.setdefault(row["start"], {})[key] = row.get("change")
        return b.wallbox_solar(stunden, preise, dt_util.get_default_time_zone())

    async def _async_vorjahr(
        self,
        now: datetime,
        preise: list[b.Preis],
        erzeugung: str,
        einspeisung: list[str],
        daten_ab: str | None,
    ) -> dict[str, Any]:
        """Jahr und Monat bis heute gegen denselben Zeitraum im Vorjahr.

        ``daten_ab``: erster Monat mit Erzeugung ("2024-02"); lag der Vergleichszeitraum
        davor, bleibt das Vorjahr leer statt 0.
        """
        out: dict[str, Any] = {}
        now = now.replace(minute=0, second=0, microsecond=0)
        try:
            vor = now.replace(year=now.year - 1)
        except ValueError:  # 29. Februar
            vor = now.replace(year=now.year - 1, day=28)
        for name, a, a_vor in (
            ("jahr", now.replace(month=1, day=1, hour=0), vor.replace(month=1, day=1, hour=0)),
            ("monat", now.replace(day=1, hour=0), vor.replace(day=1, hour=0)),
        ):
            jetzt_euro, _ = await b.ersparnis_im_zeitraum(
                preise, a, now, self._aenderung, erzeugung=erzeugung, einspeisung=einspeisung
            )
            vor_euro, vor_det = await b.ersparnis_im_zeitraum(
                preise,
                a_vor,
                vor,
                self._aenderung,
                erzeugung=erzeugung,
                einspeisung=einspeisung,
            )
            voll = daten_ab is not None and f"{a_vor.year:04d}-{a_vor.month:02d}" >= daten_ab
            out[name] = {
                "erzeugung": await self._aenderung(erzeugung, a, now),
                "erzeugung_vorjahr": await self._aenderung(erzeugung, a_vor, vor) if voll else None,
                "euro": jetzt_euro,
                "euro_vorjahr": vor_euro if voll and vor_det else None,
            }
        return out

    async def async_ertrag(self) -> dict[str, Any]:
        """Für das Panel: Amortisation, Prognose, Monate, Vorjahr (Monate 1 Stunde gemerkt)."""
        now = dt_util.now()
        sources = self.sources()
        preise = self.preise
        erzeugung = sources.get(b.ERZEUGUNG)
        conf = self.conf
        einspeisung = [s for s in (sources.get(b.EINSPEISUNG), sources.get(EINSPEISUNG_WR)) if s]
        zusatz = self._zusatz()
        key = (tuple(preise), erzeugung, tuple(einspeisung), zusatz)
        cache = self._ertrag
        if cache and cache[1] == key and now - cache[0] < ERTRAG_CACHE:
            monate, vorjahr = cache[2], cache[3]
        elif erzeugung and preise:
            monate = await b.ersparnis_je_monat(
                preise, now, self._aenderung, erzeugung=erzeugung, einspeisung=einspeisung,
                zusatz=zusatz,
            )  # fmt: skip
            erster = preise[0].ab
            beginn = datetime(erster.year, erster.month, erster.day, tzinfo=now.tzinfo)
            solar = await self._async_wallbox_solar(preise, beginn, erzeugung, einspeisung)
            for zeile in monate:
                kwh, euro = solar.get(zeile["monat"], (None, None))
                if zusatz.wallbox and zusatz.bezug:
                    zeile["wallbox_solar_kwh"] = kwh or 0.0
                    zeile["wallbox_solar_euro"] = euro or 0.0
            daten_ab = next((m["monat"] for m in monate if (m["erzeugung_kwh"] or 0) > 0), None)
            vorjahr = await self._async_vorjahr(now, preise, erzeugung, einspeisung, daten_ab)
            self._ertrag = (now, key, monate, vorjahr)
        else:
            monate, vorjahr = [], {}
        ersparnis = self._ersparnis
        datum = ersparnis.voraussichtlich(now.date()) if ersparnis else None
        kandidaten = (erzeugung, *einspeisung, zusatz.bezug, zusatz.akku_laden)
        gewaehlt = [sid for sid in (*kandidaten, zusatz.akku_entladen, zusatz.wallbox) if sid]
        return {
            "preise": bool(preise),
            "kosten": float(conf.get(OPT_KOSTEN) or 0),
            "startwert": float(conf.get(OPT_STARTWERT) or 0),
            "kwp": float(conf.get(OPT_KWP) or 0),
            "akku": bool(zusatz.akku_laden and zusatz.akku_entladen),
            "wallbox": bool(zusatz.wallbox),
            "gesamt": ersparnis.gesamt if ersparnis else None,
            "heute": ersparnis.heute if ersparnis else None,
            "jahr": ersparnis.jahr if ersparnis else None,
            "letzte_365": ersparnis.letzte_365 if ersparnis else None,
            "prozent": ersparnis.amortisation if ersparnis else None,
            "rest": ersparnis.rest if ersparnis else None,
            "voraussichtlich": datum.isoformat() if datum else None,
            "preis": (
                {
                    "bezug": preise[-1].bezug,
                    "verguetung": preise[-1].verguetung,
                    "ab": preise[-1].ab.isoformat(),
                }
                if preise
                else None
            ),
            "vorjahr": vorjahr,
            "ersatz": dict(self.ersatz),
            "ersatz_grund": dict(self.ersatz_grund),
            "ohne_statistik": await self._async_ohne_statistik(gewaehlt),
            "monate": monate,
        }

    def _bilanz(self) -> dict[str, float | None]:
        """Mengen und Kennzahlen je Zeitraum: Statistik + Zuwachs seit der letzten Abfrage."""
        sources = self.sources()
        mengen: dict[str, dict[str, float | None]] = {}
        for quelle in QUELLEN:
            sid = sources.get(quelle)
            current = self._total(quelle, sid) if sid else None
            at_query = self._basis_total.get(quelle)
            live = (
                max(0.0, current - at_query)
                if current is not None and at_query is not None
                else 0.0
            )
            mengen[quelle] = {}
            for period in b.PERIODS:
                base = self._basis.get((quelle, period))
                mengen[quelle][period] = None if base is None else base + live
        out: dict[str, float | None] = {}
        for period in b.PERIODS:
            start = self._starts[period]
            values = {q: mengen[q][period] for q in QUELLEN}
            values.update(
                b.kennzahlen(values[b.ERZEUGUNG], values[b.NETZBEZUG], values[b.EINSPEISUNG])
            )
            for menge, value in values.items():
                key = f"{menge}_{period}"
                if menge in (b.QUOTE, b.AUTARKIE):
                    out[key] = value
                else:
                    rounded = None if value is None else round(value, 2)
                    out[key] = self._monoton(key, start, rounded)
        return out

    async def _async_update_data(self) -> Daten:
        modbus_ok: bool | None = None
        if self.unit is not None:
            modbus_ok = await self._async_read_modbus()
        layout = self.layout()
        zweite = self.flaeche
        paneele = [
            Paneel(
                p["label"],
                p["string"],
                self._power(p["entities"].get("power")),
                zweite["name"] if p["label"] in zweite["paneele"] else None,
            )
            for p in layout["panels"]
        ]
        if self.unit is not None:
            code = self._werte.get("status")
            raw = None if code is None else str(int(code))
        else:
            status_id = self.entities.get(ENT_INV_STATUS)
            status_state = self.hass.states.get(status_id) if status_id else None
            raw = status_state.state if status_state else None

        now = dt_util.now()
        if (
            self._bilanz_at is None
            or now - self._bilanz_at >= BILANZ_INTERVAL
            or b.period_starts(now) != self._starts
        ):
            await self._async_refresh_bilanz(now)
        return Daten(
            layout=layout,
            lage=lage(paneele),
            status=inverter_status(raw),
            werte=dict(self._werte),
            modbus_ok=modbus_ok,
            bilanz=self._bilanz(),
            starts=dict(self._starts),
            ersparnis=self._ersparnis,
        )

    def request_bilanz(self) -> None:
        """Nächste Runde rechnet die Bilanz neu (etwa nach dem Umzug der Statistik)."""
        self._bilanz_at = None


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
