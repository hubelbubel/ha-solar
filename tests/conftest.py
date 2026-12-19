"""Gemeinsame Fixtures: echtes Home Assistant mit Sensoren wie ZCS Azzurro und tigo_rs485."""

from __future__ import annotations

from collections.abc import AsyncIterator, Generator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from modbus_connection.mock import MockModbusConnection, MockModbusUnit
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solar.const import DOMAIN

TIGO_ENTRY = "01JTIGOENTRY0000000000000A"

AZZURRO: dict[str, tuple[str, dict[str, Any]]] = {
    "sensor.pv_power": ("3120", {"unit_of_measurement": "W", "device_class": "power"}),
    "sensor.azzurro_status": ("2", {}),
    "sensor.azzurro_pv1_spannung": ("612.4", {"unit_of_measurement": "V"}),
    "sensor.azzurro_pv1_strom": ("5.1", {"unit_of_measurement": "A"}),
    "sensor.pv_generation_today": ("8.4", {"unit_of_measurement": "kWh"}),
    "sensor.pv_generation_total": ("14210.3", {"unit_of_measurement": "kWh"}),
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock: Any, enable_custom_integrations: Any) -> None:
    """Die Integration aus custom_components laden; das Panel braucht den Recorder."""


@pytest.fixture
def azzurro(hass: HomeAssistant) -> None:
    """Sensoren aus der Modbus-Konfiguration des Nutzers (Namen wie dort)."""
    for entity_id, (state, attrs) in AZZURRO.items():
        hass.states.async_set(entity_id, state, attrs)


def add_tigo(hass: HomeAssistant, powers: dict[str, float | None]) -> MockConfigEntry:
    """Eintrag von tigo_rs485 mit je einem Leistungssensor je Optimierer, Zustand gesetzt."""
    tigo = MockConfigEntry(domain="tigo_rs485", entry_id=TIGO_ENTRY, options={})
    tigo.add_to_hass(hass)
    registry = er.async_get(hass)
    for label, power in powers.items():
        ent = registry.async_get_or_create(
            "sensor",
            "tigo_rs485",
            f"{TIGO_ENTRY}_{label}_power",
            config_entry=tigo,
            suggested_object_id=f"panel_{label.lower()}_power",
        )
        state = "unavailable" if power is None else str(power)
        hass.states.async_set(ent.entity_id, state, {"unit_of_measurement": "W"})
    return tigo


@pytest.fixture
def entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            "ent_pv_power": "sensor.pv_power",
            "ent_inv_status": "sensor.azzurro_status",
            "ent_mppt1_power": "sensor.pv_power",
            "ent_pv_energy_today": "sensor.pv_generation_today",
            "tigo_string_mppt1": "A",
        },
    )


@pytest.fixture
async def loaded(hass: HomeAssistant, entry: MockConfigEntry, azzurro: None) -> MockConfigEntry:
    await hass.config.async_update(language="de")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def u32(value: int) -> list[int]:
    """uint32 als zwei Register, hohes Wort zuerst."""
    return [value >> 16, value & 0xFFFF]


# Rohwerte wie an der Anlage: Status am Netz, 3120 W an PV1, PV2 leer
AZZURRO_RAW: dict[int, int | list[int]] = {
    1028: 2,
    1156: 5001,
    1412: [6124, 510, 312, 0, 0, 0],
    1668: u32(840),
    1670: u32(142103),
    1672: u32(620),
    1674: u32(98765),
    1676: u32(90),
    1678: u32(31234),
    1680: u32(310),
    1682: u32(54321),
}

MODBUS_DATA = {
    "host": "192.168.20.20",
    "port": 502,
    "unit_id": 1,
    "ent_grid_import_total": "sensor.stromverbrauch_haus_mt6910_total_in",
    "ent_grid_export_total": "sensor.stromverbrauch_haus_mt6910_total_out",
    "tigo_string_mppt1": "A",
}


@pytest.fixture
def wr() -> MockModbusUnit:
    """Der simulierte Wechselrichter."""
    unit = MockModbusConnection().for_unit(1)
    for address, value in AZZURRO_RAW.items():
        unit.holding[address] = value
    return unit


@pytest.fixture(autouse=True)
def patch_modbus(wr: MockModbusUnit) -> Generator[None]:
    """Statt einer echten Verbindung bekommen Einrichtung und Integration den Simulator."""

    @asynccontextmanager
    async def temporary(hass: HomeAssistant, params: Any, unit_id: int) -> AsyncIterator[Any]:
        yield wr

    with (
        patch("custom_components.solar.async_get_unit", return_value=wr),
        patch("custom_components.solar.config_flow.async_get_temporary_unit", temporary),
    ):
        yield


@pytest.fixture
def zaehler(hass: HomeAssistant) -> None:
    """Netzzähler MT6910 (Tasmota) mit Gesamtständen in kWh."""
    attrs = {
        "unit_of_measurement": "kWh",
        "device_class": "energy",
        "state_class": "total_increasing",
    }
    hass.states.async_set("sensor.stromverbrauch_haus_mt6910_total_in", "13232.871", attrs)
    hass.states.async_set("sensor.stromverbrauch_haus_mt6910_total_out", "6716.598", attrs)


@pytest.fixture
def modbus_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN, unique_id=DOMAIN, version=1, minor_version=2, data=dict(MODBUS_DATA)
    )
