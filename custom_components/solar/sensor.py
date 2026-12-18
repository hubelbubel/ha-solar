"""Sensoren: Optimierer gemeldet, schwächstes Paneel, Status des Wechselrichters."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ENT_INV_STATUS
from .coordinator import SolarConfigEntry, SolarCoordinator
from .entity import SolarEntity
from .geraet.anlage import STATUS_CODES

PARALLEL_UPDATES = 0

STATUS_OTHER = "anderer"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = []
    if coordinator.data.layout.get("panels"):
        entities += [OptimiererSensor(coordinator), SchwaechstesPaneelSensor(coordinator)]
    if coordinator.entities.get(ENT_INV_STATUS):
        entities.append(StatusSensor(coordinator))
    async_add_entities(entities)


class OptimiererSensor(SolarEntity, SensorEntity):
    """Wie viele Optimierer gerade Leistung melden."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: SolarCoordinator) -> None:
        super().__init__(coordinator, "optimierer")

    @property
    def native_value(self) -> int:
        return self.coordinator.data.lage.reporting

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        lage = self.coordinator.data.lage
        return {"gesamt": lage.total, "ausgefallen": lage.off}


class SchwaechstesPaneelSensor(SolarEntity, SensorEntity):
    """Paneel mit dem kleinsten Anteil am Median seines Strings, nur bei Licht."""

    def __init__(self, coordinator: SolarCoordinator) -> None:
        super().__init__(coordinator, "schwaechstes_paneel")

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.lage.weakest

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        lage = self.coordinator.data.lage
        ratio = lage.weakest_ratio
        return {
            "anteil_am_median": round(ratio * 100) if ratio is not None else None,
            "schwach": lage.weak,
        }


class StatusSensor(SolarEntity, SensorEntity):
    """Status des Wechselrichters als Zustand mit Übersetzung; freier Text im Attribut."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: SolarCoordinator) -> None:
        super().__init__(coordinator, "status")
        self._attr_options = [*STATUS_CODES.values(), STATUS_OTHER]

    @property
    def native_value(self) -> str | None:
        status = self.coordinator.data.status
        if status is None:
            return None
        return status.key or STATUS_OTHER

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        status = self.coordinator.data.status
        return {"text": status.text if status and status.key is None else None}
