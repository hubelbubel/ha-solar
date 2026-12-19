"""Umzug von Modbus-YAML und Helfern: Verlauf und Statistik wandern auf die neuen IDs."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.history import state_changes_during_period
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics, get_metadata
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.solar.const import DOMAIN
from custom_components.solar.repairs import UmzugFlow

W = {"unit_of_measurement": "W", "device_class": "power", "state_class": "measurement"}
KWH = {"unit_of_measurement": "kWh", "device_class": "energy", "state_class": "total_increasing"}

# (Plattform, unique_id, Entitäts-ID, Zustand, Attribute)
ALT: list[tuple[str, str, str, str, dict[str, Any]]] = [
    ("modbus", "pv_power", "sensor.pv_power", "2500", W),
    ("modbus", "pv_power_total", "sensor.pv_generation_total", "14210.3", KWH),
    ("modbus", "azzurro_pv1_voltage", "sensor.azzurro_pv1_spannung", "600.1", {}),
]


async def _alt_anlegen(hass: HomeAssistant) -> MockConfigEntry:
    """Einträge wie beim Nutzer: Modbus-YAML und ein Verbrauchszähler-Helfer, mit Verlauf."""
    registry = er.async_get(hass)
    for platform, unique_id, entity_id, state, attrs in ALT:
        registry.async_get_or_create(
            "sensor", platform, unique_id, suggested_object_id=entity_id.split(".")[1]
        )
        hass.states.async_set(entity_id, state, attrs)
    helfer = MockConfigEntry(domain="utility_meter", title="Statistik Solarstrom Monatlich")
    helfer.add_to_hass(hass)
    registry.async_get_or_create(
        "sensor",
        "utility_meter",
        "a1b2c3",
        config_entry=helfer,
        suggested_object_id="statistik_solarstrom_monatlich",
    )
    hass.states.async_set("sensor.statistik_solarstrom_monatlich", "120.5", KWH)
    # Langzeitstatistik des alten Gesamtzählers
    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)
    async_import_statistics(
        hass,
        {
            "mean_type": StatisticMeanType.NONE,
            "has_sum": True,
            "name": None,
            "source": "recorder",
            "statistic_id": "sensor.pv_generation_total",
            "unit_class": "energy",
            "unit_of_measurement": "kWh",
        },
        [{"start": start + timedelta(hours=i), "state": 14200 + i, "sum": i} for i in range(3)],
    )
    await async_wait_recording_done(hass)
    return helfer


def _yaml_entfernt(hass: HomeAssistant) -> None:
    """Nach dem Neustart ohne YAML: verwaiste Einträge mit Platzhalter-Zustand."""
    for _platform, _uid, entity_id, _state, _attrs in ALT:
        hass.states.async_set(entity_id, "unavailable", {"restored": True})


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await hass.config.async_update(language="de")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _verlauf(hass: HomeAssistant, entity_id: str) -> list[str]:
    start = dt_util.utcnow() - timedelta(hours=1)
    states = await get_instance(hass).async_add_executor_job(
        state_changes_during_period, hass, start, None, entity_id
    )
    return [s.state for s in states.get(entity_id, [])]


async def test_yaml_aktiv_nichts_anlegen(
    hass: HomeAssistant, modbus_entry: MockConfigEntry
) -> None:
    await _alt_anlegen(hass)
    await _setup(hass, modbus_entry)
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, "azzurro_yaml_aktiv") is not None
    assert issues.async_get_issue(DOMAIN, "umzug") is None
    registry = er.async_get(hass)
    # was einen Vorgänger hat, wartet; der Rest ist da
    assert registry.async_get("sensor.azzurro_pv1_leistung") is None
    assert registry.async_get("sensor.pv_power").platform == "modbus"
    assert hass.states.get("sensor.azzurro_pv1_strom").state == "5.1"
    # bis zum Umzug zeigt die Einrichtung weiter auf die alten Entitäten (keine eigene da)
    assert modbus_entry.data.get("ent_mppt1_power") is None
    assert modbus_entry.data["ent_mppt1_current"] == "sensor.azzurro_pv1_strom"


async def test_umzug_zieht_verlauf_und_statistik_mit(
    hass: HomeAssistant, modbus_entry: MockConfigEntry
) -> None:
    helfer = await _alt_anlegen(hass)
    _yaml_entfernt(hass)
    await _setup(hass, modbus_entry)
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, "azzurro_yaml_aktiv") is None
    assert issues.async_get_issue(DOMAIN, "umzug") is not None

    flow = UmzugFlow(modbus_entry.entry_id)
    flow.hass = hass
    flow.handler = DOMAIN
    flow.flow_id = "umzug"
    result = await flow.async_step_init()
    liste = result["description_placeholders"]["liste"]
    assert "`sensor.pv_power` → `sensor.azzurro_pv1_leistung`" in liste
    assert "`sensor.azzurro_pv1_spannung` (bleibt)" in liste
    assert "`sensor.statistik_solarstrom_monatlich` → `sensor.solar_erzeugung_monat`" in liste
    result = await flow.async_step_confirm({})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)

    registry = er.async_get(hass)
    for entity_id in (
        "sensor.azzurro_pv1_leistung",
        "sensor.azzurro_erzeugung_gesamt",
        "sensor.azzurro_pv1_spannung",
        "sensor.solar_erzeugung_monat",
    ):
        assert registry.async_get(entity_id).platform == DOMAIN, entity_id
    assert registry.async_get("sensor.pv_power") is None
    assert hass.config_entries.async_get_entry(helfer.entry_id) is None
    assert issues.async_get_issue(DOMAIN, "umzug") is None

    # Verlauf: alter Wert unter der neuen ID, danach der neue
    verlauf = await _verlauf(hass, "sensor.azzurro_pv1_leistung")
    assert verlauf[0] == "2500"
    assert verlauf[-1] == "3120"
    assert "600.1" in await _verlauf(hass, "sensor.azzurro_pv1_spannung")
    assert "120.5" in await _verlauf(hass, "sensor.solar_erzeugung_monat")
    # Langzeitstatistik umbenannt
    meta = await get_instance(hass).async_add_executor_job(get_metadata, hass)
    assert "sensor.azzurro_erzeugung_gesamt" in meta
    assert "sensor.pv_generation_total" not in meta
    # die Einrichtung zeigt jetzt auf die eigenen Entitäten
    assert modbus_entry.data["ent_mppt1_power"] == "sensor.azzurro_pv1_leistung"
