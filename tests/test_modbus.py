"""Solar liest den Wechselrichter selbst: Entitäten, IDs, Lesefehler, Zählerschutz, Bilanz."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from modbus_connection import ModbusTimeoutError
from modbus_connection.mock import MockModbusUnit
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from .conftest import u32


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config.async_update(language="de")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: int = 11) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_entitaeten_mit_neuen_ids(
    hass: HomeAssistant, modbus_entry: MockConfigEntry, zaehler: None
) -> None:
    await _setup(hass, modbus_entry)
    assert hass.states.get("sensor.azzurro_pv1_leistung").state == "3120"
    assert hass.states.get("sensor.azzurro_pv_leistung").state == "3120"
    assert hass.states.get("sensor.azzurro_pv1_spannung").state == "612.4"
    assert hass.states.get("sensor.azzurro_netz_frequenz").state == "50.01"
    total = hass.states.get("sensor.azzurro_erzeugung_gesamt")
    assert total.state == "14210.3"
    assert total.attributes["state_class"] == "total_increasing"
    assert total.attributes["unit_of_measurement"] == "kWh"
    assert hass.states.get("sensor.azzurro_erzeugung_heute").state == "8.4"
    assert hass.states.get("sensor.azzurro_netzeinspeisung_gesamt").state == "5432.1"
    assert hass.states.get("sensor.azzurro_status").state == "2"
    assert hass.states.get("sensor.pv_anlage_status_des_wechselrichters").state == "am_netz"
    # MPPT 2 ist leer: abgeschaltet
    registry = er.async_get(hass)
    assert registry.async_get("sensor.azzurro_pv2_leistung").disabled_by is not None
    # Bilanz aus dem Netzzähler gibt es, die Ersparnis erst mit Preisen
    assert hass.states.get("sensor.solar_erzeugung_monat") is not None
    assert hass.states.get("sensor.solar_autarkie_heute") is not None
    assert hass.states.get("sensor.solar_ersparnis_gesamt") is None
    # Panel und Übersicht lesen die eigenen Entitäten
    assert modbus_entry.data["ent_pv_power"] == "sensor.azzurro_pv_leistung"
    assert modbus_entry.data["ent_pv_energy_today"] == "sensor.azzurro_erzeugung_heute"
    assert "ent_mppt2_power" not in modbus_entry.data


async def test_lesefehler_macht_nur_den_wechselrichter_unverfuegbar(
    hass: HomeAssistant,
    modbus_entry: MockConfigEntry,
    wr: MockModbusUnit,
    freezer: FrozenDateTimeFactory,
) -> None:
    await _setup(hass, modbus_entry)
    wr.fail_requests(ModbusTimeoutError("keine Antwort"))
    await _tick(hass, freezer)
    assert hass.states.get("sensor.azzurro_pv1_leistung").state == "unavailable"
    assert hass.states.get("binary_sensor.pv_anlage_problem").state == "off"
    wr.fail_requests(None)
    await _tick(hass, freezer)
    assert hass.states.get("sensor.azzurro_pv1_leistung").state == "3120"


async def test_zaehler_fallen_nicht_durch_lesefehler(
    hass: HomeAssistant,
    modbus_entry: MockConfigEntry,
    wr: MockModbusUnit,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(
        dt_util.as_utc(datetime(2026, 12, 19, 14, 0, tzinfo=dt_util.get_default_time_zone()))
    )
    await _setup(hass, modbus_entry)
    wr.holding[1670] = u32(0)
    wr.holding[1668] = u32(0)
    await _tick(hass, freezer)
    assert hass.states.get("sensor.azzurro_erzeugung_gesamt").state == "14210.3"
    assert hass.states.get("sensor.azzurro_erzeugung_heute").state == "8.4"
    wr.holding[1670] = u32(142110)
    await _tick(hass, freezer)
    assert hass.states.get("sensor.azzurro_erzeugung_gesamt").state == "14211.0"


async def test_zaehlerstand_laufend_gemerkt_und_nach_neustart_geprueft(
    hass: HomeAssistant,
    modbus_entry: MockConfigEntry,
    wr: MockModbusUnit,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """Auch der erste Wert nach einem Neustart wird am letzten guten Stand gemessen."""
    await _setup(hass, modbus_entry)
    for _ in range(31):  # gut 5 Minuten, ohne Beenden
        await _tick(hass, freezer)
    assert hass_storage["solar.zaehler"]["data"]["erzeugung_gesamt"][0] == 14210.3
    wr.holding[1670] = u32(9_000_000)
    assert await hass.config_entries.async_reload(modbus_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.azzurro_erzeugung_gesamt").state == "14210.3"
    await hass.config_entries.async_remove(modbus_entry.entry_id)
    await hass.async_block_till_done()
    assert "solar.zaehler" not in hass_storage


async def test_tageszaehler_um_mitternacht_zurueck(
    hass: HomeAssistant,
    modbus_entry: MockConfigEntry,
    wr: MockModbusUnit,
    freezer: FrozenDateTimeFactory,
) -> None:
    tz = dt_util.get_default_time_zone()
    freezer.move_to(dt_util.as_utc(datetime(2026, 12, 19, 22, 59, 50, tzinfo=tz)))
    await _setup(hass, modbus_entry)
    wr.holding[1668] = u32(0)
    await modbus_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.azzurro_erzeugung_heute").state == "8.4"  # 22:59:50
    freezer.tick(timedelta(hours=1, seconds=20))
    await modbus_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.azzurro_erzeugung_heute").state == "0.0"


def _hourly(start: datetime, hours: int, per_hour: float, base: float) -> list[dict]:
    return [
        {
            "start": start + timedelta(hours=i),
            "state": base + per_hour * (i + 1),
            "sum": per_hour * (i + 1),
        }
        for i in range(hours)
    ]


def _meta(statistic_id: str) -> dict:
    return {
        "mean_type": StatisticMeanType.NONE,
        "has_sum": True,
        "name": None,
        "source": "recorder",
        "statistic_id": statistic_id,
        "unit_class": "energy",
        "unit_of_measurement": "kWh",
    }


async def test_bilanz_und_ersparnis_aus_der_statistik(
    hass: HomeAssistant,
    modbus_entry: MockConfigEntry,
    zaehler: None,
    freezer: FrozenDateTimeFactory,
) -> None:
    tz = dt_util.get_default_time_zone()
    now = datetime(2026, 12, 19, 12, 30, tzinfo=tz)
    freezer.move_to(dt_util.as_utc(now))
    # Erzeugung 2 kWh/h, Einspeisung 0,5 kWh/h, Bezug 0,25 kWh/h, ab 1.12. 0 Uhr
    start = datetime(2026, 12, 1, tzinfo=tz)
    hours = int((now.replace(minute=0) - start).total_seconds() // 3600)
    async_import_statistics(
        hass, _meta("sensor.azzurro_erzeugung_gesamt"), _hourly(start, hours, 2.0, 14000)
    )
    async_import_statistics(
        hass,
        _meta("sensor.stromverbrauch_haus_mt6910_total_out"),
        _hourly(start, hours, 0.5, 6000),
    )
    async_import_statistics(
        hass,
        _meta("sensor.stromverbrauch_haus_mt6910_total_in"),
        _hourly(start, hours, 0.25, 13000),
    )
    for sid, per_hour in (
        ("sensor.wallbox_total", 1.0),
        ("sensor.akku_laden", 0.2),
        ("sensor.akku_entladen", 0.1),
    ):
        async_import_statistics(hass, _meta(sid), _hourly(start, hours, per_hour, 100))
    await async_wait_recording_done(hass)
    modbus_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        modbus_entry,
        options={
            "preise": "01.11.2026 30 8",
            "anschaffungskosten": 10000,
            "anlagenleistung_kwp": 9.6,
            "ent_wallbox_energie": "sensor.wallbox_total",
            "ent_akku_laden": "sensor.akku_laden",
            "ent_akku_entladen": "sensor.akku_entladen",
        },
    )
    await _setup(hass, modbus_entry)

    # 18 Tage + 12 Stunden im Dezember, davon 12 Stunden heute
    assert float(hass.states.get("sensor.solar_erzeugung_monat").state) == pytest.approx(888)
    assert float(hass.states.get("sensor.solar_einspeisung_heute").state) == pytest.approx(6)
    assert float(hass.states.get("sensor.solar_eigenverbrauch_heute").state) == pytest.approx(18)
    assert float(hass.states.get("sensor.solar_eigenverbrauchsquote_monat").state) == 75
    # Autarkie = 1,5 ÷ (1,5 + 0,25)
    assert float(hass.states.get("sensor.solar_autarkie_jahr").state) == pytest.approx(85.7)
    # Verbrauch = Eigenverbrauch + Bezug
    eigen = float(hass.states.get("sensor.solar_eigenverbrauch_monat").state)
    bezug = float(hass.states.get("sensor.solar_netzbezug_monat").state)
    verbrauch = float(hass.states.get("sensor.solar_verbrauch_monat").state)
    assert verbrauch == pytest.approx(eigen + bezug)
    # Ersparnis: 666 kWh × 0,30 € + 222 kWh × 0,08 €
    gesamt = hass.states.get("sensor.solar_ersparnis_gesamt")
    assert float(gesamt.state) == pytest.approx(666 * 0.30 + 222 * 0.08, abs=0.01)
    assert gesamt.attributes["abschnitte"][0]["ab"] == "2026-11-01"
    amort = hass.states.get("sensor.solar_amortisation")
    assert float(amort.state) == pytest.approx(2.2)
    assert amort.attributes["voraussichtlich_abbezahlt"] is not None

    # Panel „Ertrag“: Monate mit Mengen und Euro, dazu die Prognose
    ertrag = await modbus_entry.runtime_data.async_ertrag()
    assert ertrag["kosten"] == 10000
    assert ertrag["prozent"] == pytest.approx(2.2)
    assert ertrag["voraussichtlich"] is not None
    dez = next(m for m in ertrag["monate"] if m["monat"] == "2026-12")
    assert dez["erzeugung_kwh"] == pytest.approx(888)
    assert dez["eigenverbrauch_kwh"] == pytest.approx(666)
    assert dez["bezug_kwh"] == pytest.approx(111)
    assert dez["euro"] == pytest.approx(666 * 0.30 + 222 * 0.08, abs=0.01)
    # Haus = 666 + 111 − 88,8 + 44,4; ohne PV alles zum Bezugspreis
    assert dez["verbrauch_kwh"] == pytest.approx(732.6)
    assert dez["akku_euro"] == pytest.approx(44.4 * 0.30 - 88.8 * 0.08, abs=0.01)
    # je Stunde: Haus 1,5 + 0,25 − 0,2 + 0,1 = 1,65, davon 0,25 aus dem Netz
    assert dez["wallbox_solar_kwh"] == pytest.approx(444 * (1 - 0.25 / 1.65), abs=0.5)
    assert ertrag["kwp"] == 9.6
    assert ertrag["ohne_statistik"] == []
    assert ertrag["monate"][0]["monat"] == "2026-12"  # November ohne Werte fehlt
    assert ertrag["vorjahr"]["monat"]["erzeugung"] == pytest.approx(888)
    assert ertrag["vorjahr"]["monat"]["erzeugung_vorjahr"] is None


async def test_diagnose_mit_modbus(
    hass: HomeAssistant, modbus_entry: MockConfigEntry, zaehler: None, hass_client: Any
) -> None:
    await _setup(hass, modbus_entry)
    result = await get_diagnostics_for_config_entry(hass, hass_client, modbus_entry)
    assert not [k for k, v in result.items() if isinstance(v, dict) and "fehler" in v]
    assert result["entry"]["host"] == "**REDACTED**"
    assert result["modbus"]["ok"] is True
    assert result["modbus"]["werte"]["erzeugung_gesamt"] == 14210.3
    assert result["quellen_bilanz"]["erzeugung"] == "sensor.azzurro_erzeugung_gesamt"
    assert result["modbus_rohwerte"]["1028"] == 2
    assert result["umzug_offen"] == []
    assert "192.168.20.20" not in str(result)


async def test_aeltere_statistik_anhaengen(
    hass: HomeAssistant, modbus_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    now = datetime(2026, 12, 19, 12, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(dt_util.as_utc(now))
    start = dt_util.as_utc(datetime(2026, 12, 18, 0, 0, tzinfo=dt_util.get_default_time_zone()))
    alt = "sensor.zp2es006n8c514_insgesamt_erzeugte_energie"
    # alter Zähler bis gestern 12 Uhr (in Wh), der neue ab dann
    async_import_statistics(
        hass,
        {**_meta(alt), "unit_of_measurement": "Wh"},
        [
            {"start": start + timedelta(hours=i), "state": 9e6 + 1000 * i, "sum": 1000.0 * (i + 1)}
            for i in range(14)
        ],
    )
    async_import_statistics(
        hass,
        _meta("sensor.azzurro_erzeugung_gesamt"),
        _hourly(start + timedelta(hours=12), 10, 2.0, 14000),
    )
    await async_wait_recording_done(hass)
    await _setup(hass, modbus_entry)

    result = await hass.config_entries.options.async_init(modbus_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "anhaengen"}
    )
    assert result["step_id"] == "anhaengen"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"quelle": alt, "ziel": "sensor.azzurro_erzeugung_gesamt"}
    )
    assert result["type"] == "abort"
    assert result["reason"] == "angehaengt"
    assert result["description_placeholders"]["anzahl"] == "12"
    await async_wait_recording_done(hass)

    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        start,
        None,
        {"sensor.azzurro_erzeugung_gesamt"},
        "hour",
        None,
        {"sum"},
    )
    sums = [r["sum"] for r in rows["sensor.azzurro_erzeugung_gesamt"]]
    assert len(sums) == 22
    # 1 kWh je Stunde vorher (aus Wh umgerechnet), lückenlos an den neuen Zähler
    assert sums[1] - sums[0] == pytest.approx(1.0)
    assert sums[11] == pytest.approx(sums[12])  # Stunde des Wechsels zählt nicht
    assert sums[0] == pytest.approx(0)  # sonst zeigt das Dashboard die erste Stunde als Verbrauch

    # zweites Mal: nichts mehr davor
    result = await hass.config_entries.options.async_init(modbus_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "anhaengen"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"quelle": alt, "ziel": "sensor.azzurro_erzeugung_gesamt"}
    )
    assert result["errors"] == {"base": "nichts_davor"}


async def test_statistik_an_den_akkuzaehler_anhaengen(
    hass: HomeAssistant, modbus_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Selbst gerechneter Akku-Zähler durch den des Akkus ersetzen, ohne Verlauf zu verlieren."""
    now = datetime(2026, 12, 19, 12, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(dt_util.as_utc(now))
    start = dt_util.as_utc(datetime(2026, 12, 18, 0, 0, tzinfo=dt_util.get_default_time_zone()))
    alt = "sensor.marstek_venus_total_charge_kwh"
    neu = "sensor.marstek_venus_3_total_charging_energy"
    async_import_statistics(hass, _meta(alt), _hourly(start, 20, 0.5, 1100))
    async_import_statistics(hass, _meta(neu), _hourly(start + timedelta(hours=12), 8, 0.6, 1300))
    await async_wait_recording_done(hass)
    modbus_entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(modbus_entry, options={"ent_akku_laden": neu})
    assert await hass.config_entries.async_setup(modbus_entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(modbus_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "anhaengen"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"quelle": alt, "ziel": neu}
    )
    assert result["reason"] == "angehaengt"
    assert result["description_placeholders"]["anzahl"] == "12"
    await async_wait_recording_done(hass)
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, None, {neu}, "hour", None, {"sum"}
    )
    sums = [r["sum"] for r in rows[neu]]
    assert len(sums) == 20
    assert sums[0] == pytest.approx(0)
    assert sums[11] - sums[0] == pytest.approx(11 * 0.5)
    assert sums[19] - sums[12] == pytest.approx(7 * 0.6)


async def test_zaehlerstatistik_reparieren(
    hass: HomeAssistant, modbus_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    now = datetime(2026, 12, 19, 12, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(dt_util.as_utc(now))
    start = dt_util.as_utc(datetime(2026, 12, 18, 0, 0, tzinfo=dt_util.get_default_time_zone()))
    ziel = "sensor.azzurro_erzeugung_gesamt"
    rows = _hourly(start, 10, 2.0, 14000)
    # Stunde 4: Zählerstand kurz 0 gelesen, Stunde 5 bucht den ganzen Stand noch einmal
    rows[4]["state"] = 0.0
    rows[4]["sum"] = rows[3]["sum"]
    for r in rows[5:]:
        r["sum"] += 14000.0
    async_import_statistics(hass, _meta(ziel), rows)
    await async_wait_recording_done(hass)
    await _setup(hass, modbus_entry)

    result = await hass.config_entries.options.async_init(modbus_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "reparieren"}
    )
    assert result["step_id"] == "reparieren"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"statistik": ziel, "max_pro_stunde": 20}
    )
    assert result["step_id"] == "reparieren_ok"
    assert result["description_placeholders"]["anzahl"] == "1"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["type"] == "abort"
    assert result["reason"] == "repariert"
    await async_wait_recording_done(hass)

    stats = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, None, {ziel}, "hour", None, {"sum"}
    )
    sums = [r["sum"] for r in stats[ziel]]
    assert sums[-1] == pytest.approx(20.0)  # 2 kWh je Stunde, nichts doppelt

    # zweiter Lauf findet nichts mehr
    result = await hass.config_entries.options.async_init(modbus_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "reparieren"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"statistik": ziel, "max_pro_stunde": 20}
    )
    assert result["errors"] == {"base": "keine_ausreisser"}


async def test_reparieren_mit_5_minuten_werten(
    hass: HomeAssistant,
    modbus_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fehler vor den 5-Minuten-Werten: neu schreiben, danach eine gemeinsame Anpassung."""
    from custom_components.solar import statistik

    now = datetime(2026, 12, 19, 12, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(dt_util.as_utc(now))
    start = dt_util.as_utc(datetime(2026, 12, 18, 0, 0, tzinfo=dt_util.get_default_time_zone()))
    ziel = "sensor.azzurro_erzeugung_gesamt"
    rows = _hourly(start, 10, 2.0, 14000)
    rows[4]["state"] = 0.0
    rows[4]["sum"] = rows[3]["sum"]
    for r in rows[5:]:
        r["sum"] += 14000.0
    async_import_statistics(hass, _meta(ziel), rows)
    await async_wait_recording_done(hass)
    await _setup(hass, modbus_entry)

    echt = statistik._async_reihe
    grenze = (start + timedelta(hours=7)).timestamp()

    async def reihe(hass: HomeAssistant, sid: str, ab: datetime, period: str) -> list:
        if period == "5minute":
            return [{"start": grenze + 300, "sum": 0.0, "state": 0.0}]
        return await echt(hass, sid, ab, period)

    monkeypatch.setattr(statistik, "_async_reihe", reihe)
    anpassungen: list[tuple[datetime, float]] = []
    instance = get_instance(hass)
    original = instance.async_adjust_statistics

    def adjust(sid: str, ab: datetime, wert: float, unit: str) -> None:
        anpassungen.append((ab, wert))
        original(sid, ab, wert, unit)

    monkeypatch.setattr(instance, "async_adjust_statistics", adjust)
    assert await statistik.async_reparieren(hass, ziel, 20) == 1
    await async_wait_recording_done(hass)
    assert anpassungen == [(dt_util.utc_from_timestamp(grenze), pytest.approx(-14000.0))]
    stats = await instance.async_add_executor_job(
        statistics_during_period, hass, start, None, {ziel}, "hour", None, {"sum"}
    )
    sums = [r["sum"] for r in stats[ziel]]
    assert sums[-1] == pytest.approx(20.0)
    assert sums[5] - sums[4] == pytest.approx(4.0)
    assert await statistik.async_reparieren(hass, ziel, 20) == 0


async def test_netzzaehler_ohne_statistik_nimmt_wechselrichter(
    hass: HomeAssistant, modbus_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """MT6910 ohne Einheit (keine Statistik): Einspeisung und Bezug vom Wechselrichter."""
    tz = dt_util.get_default_time_zone()
    now = datetime(2026, 12, 19, 12, 30, tzinfo=tz)
    freezer.move_to(dt_util.as_utc(now))
    for sid in (
        "sensor.stromverbrauch_haus_mt6910_total_in",
        "sensor.stromverbrauch_haus_mt6910_total_out",
    ):
        hass.states.async_set(sid, "6716.6", {})
    start = datetime(2026, 12, 19, 0, 0, tzinfo=tz)
    for sid, per_hour in (
        ("sensor.azzurro_erzeugung_gesamt", 2.0),
        ("sensor.azzurro_netzeinspeisung_gesamt", 0.5),
        ("sensor.azzurro_netzbezug_gesamt", 0.25),
    ):
        async_import_statistics(hass, _meta(sid), _hourly(start, 12, per_hour, 1000))
    await async_wait_recording_done(hass)
    await _setup(hass, modbus_entry)

    coordinator = modbus_entry.runtime_data
    assert coordinator.ersatz == {
        "einspeisung": "sensor.azzurro_netzeinspeisung_gesamt",
        "netzbezug": "sensor.azzurro_netzbezug_gesamt",
    }
    assert float(hass.states.get("sensor.solar_einspeisung_heute").state) == pytest.approx(6)
    assert float(hass.states.get("sensor.solar_netzbezug_heute").state) == pytest.approx(3)


async def test_umbenannter_netzzaehler_faellt_auf(
    hass: HomeAssistant, modbus_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Die alte Statistik steht noch da, die Entität nicht: Wechselrichter, sichtbar als Ersatz."""
    now = datetime(2026, 12, 19, 12, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(dt_util.as_utc(now))
    start = dt_util.as_utc(datetime(2026, 12, 19, 0, 0, tzinfo=dt_util.get_default_time_zone()))
    for sid in (
        "sensor.stromverbrauch_haus_mt6910_total_in",
        "sensor.stromverbrauch_haus_mt6910_total_out",
        "sensor.azzurro_netzeinspeisung_gesamt",
        "sensor.azzurro_netzbezug_gesamt",
        "sensor.azzurro_erzeugung_gesamt",
    ):
        async_import_statistics(hass, _meta(sid), _hourly(start, 3, 1.0, 100))
    await async_wait_recording_done(hass)
    await _setup(hass, modbus_entry)
    coordinator = modbus_entry.runtime_data
    assert coordinator.ersatz_grund == {"einspeisung": "fehlt", "netzbezug": "fehlt"}
    zeile = next(z for z in coordinator.herkunft() if z["menge"] == "netzbezug")
    assert zeile["quelle"] == "wechselrichter"
    assert zeile["ersatz"] is True
    assert zeile["gewaehlt"] == "sensor.stromverbrauch_haus_mt6910_total_in"
    bezug = hass.states.get("sensor.solar_netzbezug_heute")
    assert bezug.attributes["quelle"] == "Wechselrichter, weil der Netzzähler nicht nutzbar ist"
    assert bezug.attributes["zaehler"] == ["sensor.azzurro_netzbezug_gesamt"]


async def test_herkunft_mit_netzzaehler(
    hass: HomeAssistant,
    modbus_entry: MockConfigEntry,
    zaehler: None,
    freezer: FrozenDateTimeFactory,
) -> None:
    now = datetime(2026, 12, 19, 12, 30, tzinfo=dt_util.get_default_time_zone())
    freezer.move_to(dt_util.as_utc(now))
    start = dt_util.as_utc(datetime(2026, 12, 19, 0, 0, tzinfo=dt_util.get_default_time_zone()))
    for sid in (
        "sensor.stromverbrauch_haus_mt6910_total_in",
        "sensor.stromverbrauch_haus_mt6910_total_out",
        "sensor.azzurro_erzeugung_gesamt",
    ):
        async_import_statistics(hass, _meta(sid), _hourly(start, 3, 1.0, 100))
    await async_wait_recording_done(hass)
    await _setup(hass, modbus_entry)
    coordinator = modbus_entry.runtime_data
    assert [(z["menge"], z["quelle"], z["ersatz"]) for z in coordinator.herkunft()] == [
        ("erzeugung", "wechselrichter", False),
        ("netzbezug", "zaehler", False),
        ("einspeisung", "zaehler", False),
    ]
    assert coordinator.bilanz_entities()["verbrauch_heute"] == "sensor.solar_verbrauch_heute"
    autarkie = hass.states.get("sensor.solar_autarkie_heute")
    assert autarkie.attributes["quelle"] == "Netzzähler und Wechselrichter"
