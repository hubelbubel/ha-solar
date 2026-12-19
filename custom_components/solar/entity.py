"""Gemeinsame Basis der Entitäten."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SolarCoordinator


def anlage_device(entry_id: str) -> DeviceInfo:
    """Gerät „PV-Anlage“: Bewertung, Bilanz und Ersparnis."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        translation_key="anlage",
        entry_type=DeviceEntryType.SERVICE,
    )


def wechselrichter_device(entry_id: str) -> DeviceInfo:
    """Gerät „Wechselrichter“: Werte, die Solar selbst per Modbus liest."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_azzurro")},
        translation_key="wechselrichter",
        manufacturer="ZCS",
        model="Azzurro HYD",
    )


class SolarEntity(CoordinatorEntity[SolarCoordinator]):
    """Eine Entität am Gerät „PV-Anlage“; Name aus der Übersetzung.

    ``entity_id`` legt die ID fest (nur beim ersten Anlegen, danach gilt das Register),
    damit die IDs nicht vom Gerätenamen und der Sprache abhängen.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SolarCoordinator,
        key: str,
        *,
        unique_id: str | None = None,
        entity_id: str | None = None,
        device: DeviceInfo | None = None,
        translation_key: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_translation_key = translation_key or key
        self._attr_unique_id = unique_id or f"{entry_id}_{key}"
        self._attr_device_info = device or anlage_device(entry_id)
        if entity_id:
            self.entity_id = entity_id
