"""Hausbild: Auswahl der Live-Sensoren aus Optionen, Energy Hub oder bekannten Namen."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar.const import DOMAIN
from custom_components.solar.hausbild import fuer_panel

W = {"unit_of_measurement": "W"}


def test_ohne_sensoren_leer_aber_an(hass: HomeAssistant) -> None:
    assert fuer_panel(hass, {}) == {
        "an": True,
        "entitaeten": {},
        "vorzeichen": {"netz": 1, "akku": 1},
    }


def test_bekannte_namen_ohne_energy_hub(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.netz_leistung", "-480", W)
    hass.states.async_set("sensor.go_echarger_250562_power_total", "0", W)
    assert fuer_panel(hass, {})["entitaeten"] == {
        "netz": "sensor.netz_leistung",
        "wallbox": "sensor.go_echarger_250562_power_total",
    }


def test_auswahl_des_energy_hub_mit_vorzeichen(hass: HomeAssistant) -> None:
    for eid in ("sensor.netz_leistung", "sensor.zaehler", "sensor.speicher"):
        hass.states.async_set(eid, "1", W)
    MockConfigEntry(
        domain="energy_hub",
        data={"ent_grid_power": "sensor.zaehler", "grid_sign": "export_positive"},
        options={
            "ent_battery_power": "sensor.speicher",
            "battery_sign": "charge_positive",
            "ent_battery_soc": "sensor.gibt_es_nicht",
        },
    ).add_to_hass(hass)
    assert fuer_panel(hass, {}) == {
        "an": True,
        "entitaeten": {"netz": "sensor.zaehler", "akku": "sensor.speicher"},
        "vorzeichen": {"netz": -1, "akku": -1},
    }


async def test_optionen_gelten_auch_leer(
    hass: HomeAssistant, loaded: MockConfigEntry, hass_ws_client: Any
) -> None:
    hass.states.async_set("sensor.netz_leistung", "-480", W)
    hass.states.async_set("sensor.marstek_venus_3_battery_soc", "82")
    flow = hass.config_entries.options
    result = await flow.async_init(loaded.entry_id)
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "hausbild"})
    vorschlag = {
        str(key): (key.description or {}).get("suggested_value")
        for key in result["data_schema"].schema
    }
    assert vorschlag["ent_grid_power"] == "sensor.netz_leistung"
    assert vorschlag["ent_wallbox_power"] is None
    result = await flow.async_configure(
        result["flow_id"],
        {
            "hausbild": True,
            "ent_grid_power": "sensor.netz_leistung",
            "grid_sign": "export_positive",
            "battery_sign": "discharge_positive",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": f"{DOMAIN}/config"})
    # der geleerte Ladestand kommt nicht als Vorschlag zurück
    assert (await ws.receive_json())["result"]["hausbild"] == {
        "an": True,
        "entitaeten": {"netz": "sensor.netz_leistung"},
        "vorzeichen": {"netz": -1, "akku": 1},
    }


async def test_abschalten(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    flow = hass.config_entries.options
    result = await flow.async_init(loaded.entry_id)
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "hausbild"})
    await flow.async_configure(
        result["flow_id"],
        {
            "hausbild": False,
            "grid_sign": "import_positive",
            "battery_sign": "discharge_positive",
        },
    )
    assert fuer_panel(hass, loaded.options)["an"] is False
