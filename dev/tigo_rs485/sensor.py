"""Sensoren je Optimierer mit Unique-IDs wie in tigo_rs485 (`<entry_id>_<label>_<key>`)."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

GROESSEN = {
    "power": ("W", SensorDeviceClass.POWER),
    "voltage_in": ("V", SensorDeviceClass.VOLTAGE),
    "current": ("A", SensorDeviceClass.CURRENT),
}


def leistung(nummer: int) -> float:
    """Feste Leistung je Paneel; A13 liegt im Schatten."""
    return 60.0 if nummer == 13 else 190.0 + (nummer * 7) % 23


class Optimierer(SensorEntity):
    """Ein Messwert eines Optimierers."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_should_poll = False

    def __init__(self, entry_id: str, nummer: int, key: str) -> None:
        self._attr_unique_id = f"{entry_id}_A{nummer}_{key}"
        self._attr_name = f"Panel A{nummer} {key}"
        self._attr_native_unit_of_measurement, self._attr_device_class = GROESSEN[key]
        watt = leistung(nummer)
        werte = {"power": watt, "voltage_in": 38.2, "current": watt / 38.2}
        self._attr_native_value = round(werte[key], 2)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities(
        Optimierer(entry.entry_id, nummer, key) for nummer in range(1, 17) for key in GROESSEN
    )
