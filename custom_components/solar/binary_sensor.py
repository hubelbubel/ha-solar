"""Problem-Sensor: Fehler am Wechselrichter oder Optimierer, die bei Licht nichts liefern."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SolarConfigEntry, SolarCoordinator
from .entity import SolarEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([ProblemSensor(entry.runtime_data)])


def probleme(coordinator: SolarCoordinator) -> list[str]:
    """Probleme als Schlüssel mit Bezug, z. B. 'optimierer_aus:A3'."""
    data = coordinator.data
    out: list[str] = []
    if data.status is not None and data.status.fault:
        out.append(f"wechselrichter_fehler:{data.status.text}")
    out += [f"optimierer_aus:{label}" for label in data.lage.off]
    return out


class ProblemSensor(SolarEntity, BinarySensorEntity):
    """An, solange der Wechselrichter einen Fehler meldet oder ein Optimierer bei Licht ausfällt."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: SolarCoordinator) -> None:
        super().__init__(coordinator, "problem")

    @property
    def is_on(self) -> bool:
        return bool(probleme(self.coordinator))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"probleme": probleme(self.coordinator)}
