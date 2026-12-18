"""Einrichtung und Neu-Konfigurieren."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar.config_flow import suggestions
from custom_components.solar.const import DOMAIN

from .conftest import add_tigo


def _suggested(result: dict, key: str) -> str | None:
    for marker in result["data_schema"].schema:
        if str(marker) == key:
            return (marker.description or {}).get("suggested_value")
    raise KeyError(key)


async def test_vorschlaege_aus_den_azzurro_namen(hass: HomeAssistant, azzurro: None) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert _suggested(result, "ent_pv_power") == "sensor.pv_power"
    assert _suggested(result, "ent_mppt1_voltage") == "sensor.azzurro_pv1_spannung"
    # was es nicht gibt, wird nicht vorgeschlagen
    assert _suggested(result, "ent_mppt2_power") is None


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


async def test_ohne_sensoren_und_ohne_tigo_fehler(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "nothing_selected"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"ent_pv_power": "sensor.pv_power", "tigo_string_mppt1": " A "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"ent_pv_power": "sensor.pv_power", "tigo_string_mppt1": "A"}
    assert result["result"].unique_id == DOMAIN


async def test_nur_tigo_reicht(hass: HomeAssistant) -> None:
    add_tigo(hass, {"A1": 200.0})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_nur_ein_eintrag(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_neu_konfigurieren(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    result = await loaded.start_reconfigure_flow(hass)
    assert _suggested(result, "ent_inv_status") == "sensor.azzurro_status"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "nothing_selected"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"ent_pv_power": "sensor.pv_power"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert dict(loaded.data) == {"ent_pv_power": "sensor.pv_power"}
