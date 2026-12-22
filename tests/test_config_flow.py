"""Einrichtung, Neu-Konfigurieren und Optionen."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from modbus_connection import ModbusTimeoutError
from modbus_connection.mock import MockModbusUnit
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar.config_flow import _vorschlag, suggestions
from custom_components.solar.const import DOMAIN, ZUSATZ_VORSCHLAG

from .conftest import add_tigo

MODBUS = {"host": "192.168.20.20", "port": 502, "unit_id": 1}


def _suggested(result: dict, key: str) -> str | None:
    for marker in result["data_schema"].schema:
        if str(marker) == key:
            return (marker.description or {}).get("suggested_value")
    raise KeyError(key)


def _fields(result: dict) -> list[str]:
    return [str(marker) for marker in result["data_schema"].schema]


async def _start(hass: HomeAssistant, modbus: dict) -> dict:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(result["flow_id"], modbus)


async def test_mit_modbus_keine_sensorfelder(
    hass: HomeAssistant, azzurro: None, zaehler: None
) -> None:
    result = await _start(hass, MODBUS)
    assert result["step_id"] == "quellen"
    assert "ent_pv_power" not in _fields(result)
    assert _suggested(result, "ent_grid_export_total") == (
        "sensor.stromverbrauch_haus_mt6910_total_out"
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "ent_grid_import_total": "sensor.stromverbrauch_haus_mt6910_total_in",
            "ent_grid_export_total": "sensor.stromverbrauch_haus_mt6910_total_out",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Azzurro Solar"
    assert result["data"]["host"] == "192.168.20.20"
    assert result["data"]["unit_id"] == 1


async def test_wechselrichter_antwortet_nicht(hass: HomeAssistant, wr: MockModbusUnit) -> None:
    wr.fail_requests(ModbusTimeoutError("keine Antwort"))
    result = await _start(hass, MODBUS)
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_ohne_modbus_vorschlaege_aus_den_azzurro_namen(
    hass: HomeAssistant, azzurro: None
) -> None:
    result = await _start(hass, {"port": 502, "unit_id": 1})
    assert result["step_id"] == "quellen"
    assert _suggested(result, "ent_pv_power") == "sensor.pv_power"
    assert _suggested(result, "ent_mppt1_voltage") == "sensor.azzurro_pv1_spannung"
    # was es nicht gibt, wird nicht vorgeschlagen
    assert _suggested(result, "ent_mppt2_power") is None
    assert _suggested(result, "ent_grid_import_total") is None


async def test_uebernimmt_die_auswahl_des_energy_hub(hass: HomeAssistant, azzurro: None) -> None:
    MockConfigEntry(
        domain="energy_hub",
        data={},
        options={
            "ent_pv_power": "sensor.pv_power",
            "ent_mppt1_current": "sensor.azzurro_pv1_strom",
            "ent_mppt2_power": "sensor.gibt_es_nicht",
            "tigo_string_mppt1": "A",
            "ent_outdoor": "sensor.aussen",
        },
    ).add_to_hass(hass)
    assert suggestions(hass) == {
        "ent_pv_power": "sensor.pv_power",
        "ent_mppt1_current": "sensor.azzurro_pv1_strom",
        "tigo_string_mppt1": "A",
    }


async def test_ohne_alles_fehler(hass: HomeAssistant) -> None:
    result = await _start(hass, {"port": 502, "unit_id": 1})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "nothing_selected"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"ent_pv_power": "sensor.pv_power", "tigo_string_mppt1": " A "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # ohne Adresse bleibt nichts vom Modbus-Schritt übrig
    assert result["data"] == {"ent_pv_power": "sensor.pv_power", "tigo_string_mppt1": "A"}
    assert result["result"].unique_id == DOMAIN


async def test_nur_tigo_reicht(hass: HomeAssistant) -> None:
    add_tigo(hass, {"A1": 200.0})
    result = await _start(hass, {"port": 502, "unit_id": 1})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_nur_ein_eintrag(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_neu_konfigurieren_auf_modbus(
    hass: HomeAssistant, loaded: MockConfigEntry, zaehler: None
) -> None:
    result = await loaded.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], MODBUS)
    assert result["step_id"] == "reconfigure_quellen"
    # Netzzähler werden vorgeschlagen, Sensoren des Wechselrichters fragt es nicht mehr
    assert _suggested(result, "ent_grid_import_total") == (
        "sensor.stromverbrauch_haus_mt6910_total_in"
    )
    assert "ent_pv_power" not in _fields(result)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"tigo_string_mppt1": "A"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert loaded.data["host"] == "192.168.20.20"
    assert loaded.data["ent_pv_power"] == "sensor.azzurro_pv_leistung"


async def test_neu_konfigurieren_ohne_modbus(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    result = await loaded.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"port": 502, "unit_id": 1}
    )
    assert _suggested(result, "ent_inv_status") == "sensor.azzurro_status"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "nothing_selected"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"ent_pv_power": "sensor.pv_power"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert dict(loaded.data) == {"ent_pv_power": "sensor.pv_power"}


async def test_optionen_preise(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    result = await hass.config_entries.options.async_init(loaded.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "ersparnis"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"anschaffungskosten": 14000, "preise": "01.05.2023 32,5\n"}
    )
    assert result["errors"] == {"preise": "preis_zeile"}
    assert result["description_placeholders"]["zeile"] == "1"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"anschaffungskosten": 14000, "preise": "01.05.2023 32,5 8,2\n01.01.2025 29 7,9"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert loaded.options["anschaffungskosten"] == 14000
    assert loaded.options["ersparnis_startwert"] == 0


def test_netzzaehler_neue_namen_zuerst(hass: HomeAssistant, zaehler: None) -> None:
    assert suggestions(hass)["ent_grid_import_total"].endswith("mt6910_total_in")
    hass.states.async_set("sensor.netz_bezug_gesamt", "13337.4", {"unit_of_measurement": "kWh"})
    grid = suggestions(hass)
    assert grid["ent_grid_import_total"] == "sensor.netz_bezug_gesamt"
    assert grid["ent_grid_export_total"].endswith("mt6910_total_out")


def test_vorschlag_nur_mit_statistik(hass: HomeAssistant) -> None:
    """Der go-e meldet seinen Gesamtzähler zweimal, nur einer hat eine Statistik."""
    wh = {"unit_of_measurement": "Wh", "device_class": "energy"}
    zaehlt = {**wh, "state_class": "total_increasing"}
    hass.states.async_set("sensor.go_echarger_250562_total_energy_charged", "2163910", wh)
    assert _vorschlag(hass, ZUSATZ_VORSCHLAG["ent_wallbox_energie"]) is None
    hass.states.async_set("sensor.go_echarger_250562_eto", "2163910", zaehlt)
    hass.states.async_set("sensor.go_echarger_250562_total_energy_charged", "2163910", zaehlt)
    assert _vorschlag(hass, ZUSATZ_VORSCHLAG["ent_wallbox_energie"]) == (
        "sensor.go_echarger_250562_eto"
    )
    hass.states.async_set("sensor.marstek_venus_total_charge_kwh", "1190", zaehlt)
    hass.states.async_set("sensor.marstek_venus_3_total_charging_energy", "1300", zaehlt)
    assert _vorschlag(hass, ZUSATZ_VORSCHLAG["ent_akku_laden"]) == (
        "sensor.marstek_venus_3_total_charging_energy"
    )
