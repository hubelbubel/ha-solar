"""Sensoren: Wechselrichter (Modbus), Bilanz, Ersparnis und die Bewertung der Optimierer."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import ENT_GRID_EXPORT, ENT_GRID_IMPORT, ENT_INV_STATUS, ENT_PV_ENERGY_TOTAL
from .coordinator import SolarConfigEntry, SolarCoordinator, azzurro_unique_id
from .entity import SolarEntity, wechselrichter_device
from .geraet import bilanz as b
from .geraet.anlage import STATUS_CODES
from .geraet.azzurro import PV_LEISTUNG, REGISTERS, Register
from .migration import pending_unique_ids

PARALLEL_UPDATES = 0

STATUS_OTHER = "anderer"


def bilanz_keys(coordinator: SolarCoordinator) -> list[str]:
    """Welche Zähler und Kennzahlen es gibt, je nach vorhandenen Quellen."""
    conf = coordinator.conf
    erz = coordinator.modbus or bool(conf.get(ENT_PV_ENERGY_TOTAL))
    bezug = bool(conf.get(ENT_GRID_IMPORT))
    einsp = bool(conf.get(ENT_GRID_EXPORT))
    mengen: list[str] = []
    if erz:
        mengen.append(b.ERZEUGUNG)
    if bezug:
        mengen.append(b.NETZBEZUG)
    if einsp:
        mengen.append(b.EINSPEISUNG)
    if erz and einsp:
        mengen += [b.EIGENVERBRAUCH, b.QUOTE]
    if erz and einsp and bezug:
        mengen += [b.AUTARKIE, b.VERBRAUCH]
    keys = [f"{m}_{p}" for m in mengen for p in b.PERIODS]
    # „Erzeugung heute“ liefert der Wechselrichter selbst
    return [k for k in keys if k != f"{b.ERZEUGUNG}_{b.HEUTE}"]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SolarConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = []
    if coordinator.data.layout.get("panels"):
        entities += [OptimiererSensor(coordinator), SchwaechstesPaneelSensor(coordinator)]
    if coordinator.modbus or coordinator.entities.get(ENT_INV_STATUS):
        entities.append(StatusSensor(coordinator))
    if coordinator.unit is not None:
        entities += [AzzurroSensor(coordinator, reg) for reg in REGISTERS]
        entities.append(PvLeistungSensor(coordinator))
    entities += [BilanzSensor(coordinator, key) for key in bilanz_keys(coordinator)]
    if coordinator.preise:
        entities += [
            ErsparnisSensor(coordinator, "heute"),
            ErsparnisSensor(coordinator, "jahr"),
            ErsparnisSensor(coordinator, "gesamt"),
            AmortisationSensor(coordinator),
        ]
    # Was noch auf den Umzug aus der YAML oder von einem Helfer wartet, kommt danach
    pending = pending_unique_ids(hass, entry)
    async_add_entities([e for e in entities if e.unique_id not in pending])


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
    """Paneel mit dem kleinsten Anteil am Median in String und Dachfläche, nur bei Licht."""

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


class AzzurroSensor(SolarEntity, SensorEntity):
    """Ein Register des Wechselrichters, gelesen per Modbus."""

    def __init__(self, coordinator: SolarCoordinator, reg: Register) -> None:
        entry_id = coordinator.config_entry.entry_id
        super().__init__(
            coordinator,
            reg.key,
            unique_id=azzurro_unique_id(entry_id, reg.key),
            entity_id=reg.entity_id,
            device=wechselrichter_device(entry_id),
            translation_key=f"wr_{reg.key}",
        )
        self._key = reg.key
        self._attr_native_unit_of_measurement = reg.unit
        self._attr_device_class = SensorDeviceClass(reg.device_class) if reg.device_class else None
        self._attr_state_class = SensorStateClass(reg.state_class) if reg.state_class else None
        self._attr_suggested_display_precision = reg.precision
        self._attr_entity_registry_enabled_default = reg.enabled
        if reg.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        data = self.coordinator.data
        return super().available and bool(data.modbus_ok) and data.werte.get(self._key) is not None

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.werte.get(self._key)


class PvLeistungSensor(AzzurroSensor):
    """PV1 + PV2: die Leistung aller Module."""

    def __init__(self, coordinator: SolarCoordinator) -> None:
        reg = Register(PV_LEISTUNG, 0, 1, 1, "W", "power", "measurement", None)
        super().__init__(coordinator, reg)


class BilanzSensor(SolarEntity, SensorEntity):
    """Menge (kWh) oder Kennzahl (%) für heute, diesen Monat oder dieses Jahr."""

    def __init__(self, coordinator: SolarCoordinator, key: str) -> None:
        super().__init__(coordinator, key, entity_id=f"sensor.solar_{key}")
        self._key = key
        self._period = key.rsplit("_", 1)[1]
        if key.startswith((b.QUOTE, b.AUTARKIE)):
            self._attr_native_unit_of_measurement = PERCENTAGE
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_suggested_display_precision = 0
            self._attr_icon = "mdi:percent-circle-outline"
        else:
            self._attr_native_unit_of_measurement = "kWh"
            self._attr_device_class = SensorDeviceClass.ENERGY
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
            self._attr_suggested_display_precision = 1
        if self._period == b.JAHR and key.startswith((b.NETZBEZUG, b.EINSPEISUNG)):
            self._attr_entity_registry_enabled_default = False

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.bilanz.get(self._key)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        start = self.coordinator.data.starts.get(self._period)
        return {
            "seit": start.isoformat() if start else None,
            **quellen_text(self._key.rsplit("_", 1)[0], self.coordinator.herkunft()),
        }


def quellen_text(menge: str, herkunft: list[dict[str, Any]]) -> dict[str, Any]:
    """Attribute ``quelle`` (Text) und ``zaehler`` (Entitäten), aus denen eine Menge entsteht."""
    noetig = {
        b.EIGENVERBRAUCH: (b.ERZEUGUNG, b.EINSPEISUNG),
        b.QUOTE: (b.ERZEUGUNG, b.EINSPEISUNG),
        b.AUTARKIE: (b.ERZEUGUNG, b.EINSPEISUNG, b.NETZBEZUG),
        b.VERBRAUCH: (b.ERZEUGUNG, b.EINSPEISUNG, b.NETZBEZUG),
    }.get(menge, (menge,))
    zeilen = [z for z in herkunft if z["menge"] in noetig]
    namen = {
        "Wechselrichter, weil der Netzzähler nicht nutzbar ist"
        if z["ersatz"]
        else "Wechselrichter"
        if z["quelle"] == "wechselrichter"
        else "Netzzähler"
        for z in zeilen
    }
    if len(namen) > 1 and any("weil" in n for n in namen):
        namen.discard("Wechselrichter")
    return {"quelle": " und ".join(sorted(namen)) or None, "zaehler": [z["entity"] for z in zeilen]}


class ErsparnisSensor(SolarEntity, SensorEntity):
    """Gesparte Stromkosten in €: Eigenverbrauch × Bezugspreis + Einspeisung × Vergütung."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "EUR"
    _attr_state_class = SensorStateClass.TOTAL
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: SolarCoordinator, period: str) -> None:
        key = f"ersparnis_{period}"
        super().__init__(coordinator, key, entity_id=f"sensor.solar_{key}")
        self._period = period

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.ersparnis is not None

    @property
    def native_value(self) -> float | None:
        ersparnis = self.coordinator.data.ersparnis
        return None if ersparnis is None else getattr(ersparnis, self._period)

    @property
    def last_reset(self) -> datetime | None:
        if self._period == "gesamt":
            return None
        return self.coordinator.data.starts.get(b.HEUTE if self._period == "heute" else b.JAHR)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        ersparnis = self.coordinator.data.ersparnis
        if self._period != "gesamt" or ersparnis is None:
            return None
        return {"abschnitte": ersparnis.details}


class AmortisationSensor(SolarEntity, SensorEntity):
    """Anteil der Anschaffungskosten, den die Ersparnis schon gedeckt hat."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:cash-check"

    def __init__(self, coordinator: SolarCoordinator) -> None:
        super().__init__(coordinator, "amortisation", entity_id="sensor.solar_amortisation")

    @property
    def available(self) -> bool:
        ersparnis = self.coordinator.data.ersparnis
        return super().available and ersparnis is not None and ersparnis.kosten > 0

    @property
    def native_value(self) -> float | None:
        ersparnis = self.coordinator.data.ersparnis
        return None if ersparnis is None else ersparnis.amortisation

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        ersparnis = self.coordinator.data.ersparnis
        if ersparnis is None:
            return {}
        datum = ersparnis.voraussichtlich(dt_util.now().date())
        return {
            "anschaffungskosten": ersparnis.kosten,
            "ersparnis": ersparnis.gesamt,
            "offen": ersparnis.rest,
            "ersparnis_letzte_365_tage": ersparnis.letzte_365,
            "voraussichtlich_abbezahlt": datum.isoformat() if datum else None,
        }
