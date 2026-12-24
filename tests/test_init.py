"""Einrichtung, Entitäten, Panel, Websocket und Diagnose in einem echten Home Assistant."""

from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)

from custom_components.solar.const import VERSION

from .conftest import add_tigo


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_ohne_tigo_nur_status_und_problem(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    assert loaded.state is ConfigEntryState.LOADED
    status = hass.states.get("sensor.pv_anlage_status_des_wechselrichters")
    assert status.state == "am_netz"
    assert status.attributes["text"] is None  # nur bei unbekannten Codes
    assert hass.states.get("binary_sensor.pv_anlage_problem").state == "off"
    assert hass.states.get("sensor.pv_anlage_optimierer_gemeldet") is None
    assert "solar" in hass.data["frontend_panels"]


async def test_optimierer_und_ausfall_bei_licht(
    hass: HomeAssistant, entry: MockConfigEntry, azzurro: None, freezer: FrozenDateTimeFactory
) -> None:
    await hass.config.async_update(language="de")
    add_tigo(hass, {"A1": 240.0, "A2": 250.0, "A3": 0.0, "A4": 150.0})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    gemeldet = hass.states.get("sensor.pv_anlage_optimierer_gemeldet")
    assert gemeldet.state == "3"
    assert gemeldet.attributes["gesamt"] == 4
    assert gemeldet.attributes["ausgefallen"] == ["A3"]
    weakest = hass.states.get("sensor.pv_anlage_schwachstes_paneel")
    assert weakest.state == "A3"  # ausgefallen zählt als 0 %
    assert weakest.attributes["schwach"] == ["A4"]
    problem = hass.states.get("binary_sensor.pv_anlage_problem")
    assert problem.state == "on"
    assert problem.attributes["probleme"] == ["optimierer_aus:A3"]

    # Wechselrichter meldet einen Fehler, A3 ist wieder da
    hass.states.async_set("sensor.azzurro_status", "4")
    hass.states.async_set("sensor.panel_a3_power", "245", {"unit_of_measurement": "W"})
    await _tick(hass, freezer)
    problem = hass.states.get("binary_sensor.pv_anlage_problem")
    assert problem.attributes["probleme"] == ["wechselrichter_fehler:fehler_behebbar"]


async def test_nachts_kein_problem(
    hass: HomeAssistant, entry: MockConfigEntry, azzurro: None
) -> None:
    add_tigo(hass, {"A1": 0.0, "A2": 0.0, "A3": None})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.pv_system_problem").state == "off"


async def test_websocket_config_layout_und_raster(
    hass: HomeAssistant, entry: MockConfigEntry, azzurro: None, hass_ws_client: Any
) -> None:
    add_tigo(hass, {"A1": 240.0, "A2": 250.0})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ws = await hass_ws_client(hass)

    await ws.send_json_auto_id({"type": "solar/config"})
    cfg = (await ws.receive_json())["result"]
    assert cfg["entities"]["ent_pv_power"] == "sensor.pv_power"
    assert cfg["settings"] == {"tigo_string_mppt1": "A", "tigo_string_mppt2": ""}
    assert cfg["grid_from_energy_hub"] is False
    assert cfg["herkunft"] == []  # ohne Gesamtzähler keine Bilanz
    assert cfg["bilanz"] == {}

    await ws.send_json_auto_id({"type": "solar/set_grid", "grid": {"A1": [0, 1], "A2": [0, 0]}})
    assert (await ws.receive_json())["success"]
    await ws.send_json_auto_id({"type": "solar/layout"})
    layout = (await ws.receive_json())["result"]
    assert [p["label"] for p in layout["panels"]] == ["A1", "A2"]
    assert layout["panels"][0]["entities"]["power"] == "sensor.panel_a1_power"
    assert layout["grid"] == {"A1": [0, 1], "A2": [0, 0]}

    await ws.send_json_auto_id({"type": "solar/set_grid", "grid": {"A1": [0, 100]}})
    assert not (await ws.receive_json())["success"]


async def test_anordnung_aus_dem_energy_hub(
    hass: HomeAssistant, entry: MockConfigEntry, azzurro: None, hass_ws_client: Any
) -> None:
    path = Path(hass.config.path(".storage", "energy_hub.state"))
    raw = json.dumps({"version": 1, "data": {"pv_grid": {"A1": [2, 3], "X": "kaputt"}}})
    await hass.async_add_executor_job(lambda: path.parent.mkdir(parents=True, exist_ok=True))
    await hass.async_add_executor_job(path.write_text, raw)
    try:
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    finally:
        await hass.async_add_executor_job(path.unlink)  # das Testverzeichnis teilen sich alle Tests
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "solar/layout"})
    assert (await ws.receive_json())["result"]["grid"] == {"A1": [2, 3]}
    await ws.send_json_auto_id({"type": "solar/config"})
    assert (await ws.receive_json())["result"]["grid_from_energy_hub"] is True


async def test_entladen_entfernt_das_panel(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert loaded.state is ConfigEntryState.NOT_LOADED
    assert "solar" not in hass.data.get("frontend_panels", {})


async def test_karte_wird_im_frontend_geladen(
    hass: HomeAssistant, loaded: MockConfigEntry, hass_client: Any
) -> None:
    """Die Karte fürs Dashboard kommt mit der Version in der Adresse und ist abrufbar."""
    url = f"/solar_static/solar-karten.js?v={VERSION}"
    assert url in hass.data["frontend_extra_module_url"].urls
    client = await hass_client()
    for name in ("solar-karten.js", "solar-panel.js"):
        response = await client.get(f"/solar_static/{name}?v={VERSION}")
        assert response.status == 200


async def test_diagnose(hass: HomeAssistant, loaded: MockConfigEntry, hass_client: Any) -> None:
    result = await get_diagnostics_for_config_entry(hass, hass_client, loaded)
    assert not [k for k, v in result.items() if isinstance(v, dict) and "fehler" in v]
    assert result["entities"]["ent_pv_power"] == "sensor.pv_power"
    assert result["status"]["key"] == "am_netz"
    gewaehlt = {e["entity_id"]: e for e in result["gewaehlte_entitaeten"]}
    assert gewaehlt["sensor.pv_power"]["zustand"] == "3120"
    assert gewaehlt["sensor.pv_power"]["einheit"] == "W"
    assert "monate" in result["ertrag"]
    assert result["version"]
