"""Konstanten der Integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "solar"
VERSION: Final = "0.1.0b1"
SCAN_INTERVAL: Final = timedelta(seconds=30)

PANEL_URL: Final = "solar"
PANEL_TITLE: Final = "Solar"
PANEL_ICON: Final = "mdi:solar-power-variant-outline"
STATIC_URL: Final = "/solar_static"

STORE_VERSION: Final = 1
STORE_KEY: Final = f"{DOMAIN}.daten"

TIGO_DOMAIN: Final = "tigo_rs485"
ENERGY_HUB_DOMAIN: Final = "energy_hub"
# Gespeicherter Zustand des Energy Hub, aus dem die Anordnung der Kacheln übernommen wird
ENERGY_HUB_STORE: Final = "energy_hub.state"

# Entitäten des Wechselrichters. Die Schlüssel heißen wie im Energy Hub, damit die
# Einrichtung dessen Auswahl übernehmen kann.
ENT_PV_POWER: Final = "ent_pv_power"
ENT_INV_STATUS: Final = "ent_inv_status"
ENT_MPPT1_POWER: Final = "ent_mppt1_power"
ENT_MPPT1_VOLTAGE: Final = "ent_mppt1_voltage"
ENT_MPPT1_CURRENT: Final = "ent_mppt1_current"
ENT_MPPT2_POWER: Final = "ent_mppt2_power"
ENT_MPPT2_VOLTAGE: Final = "ent_mppt2_voltage"
ENT_MPPT2_CURRENT: Final = "ent_mppt2_current"
ENT_GRID_FREQUENCY: Final = "ent_grid_frequency"
ENT_PV_ENERGY_TODAY: Final = "ent_pv_energy_today"
ENT_PV_ENERGY_TOTAL: Final = "ent_pv_energy_total"
ENT_LOAD_ENERGY_TODAY: Final = "ent_load_energy_today"
ENT_LOAD_ENERGY_TOTAL: Final = "ent_load_energy_total"
ENT_IMPORT_ENERGY_TODAY: Final = "ent_import_energy_today"
ENT_IMPORT_ENERGY_TOTAL: Final = "ent_import_energy_total"
ENT_EXPORT_ENERGY_TODAY: Final = "ent_export_energy_today"
ENT_EXPORT_ENERGY_TOTAL: Final = "ent_export_energy_total"

TIGO_MPPT1: Final = "tigo_string_mppt1"
TIGO_MPPT2: Final = "tigo_string_mppt2"

# Reihenfolge in der Einrichtung: (Schlüssel, Gerätklasse für die Auswahl)
INVERTER_FIELDS: Final[tuple[tuple[str, str | None], ...]] = (
    (ENT_PV_POWER, "power"),
    (ENT_INV_STATUS, None),
    (ENT_MPPT1_POWER, "power"),
    (ENT_MPPT1_VOLTAGE, "voltage"),
    (ENT_MPPT1_CURRENT, "current"),
    (ENT_MPPT2_POWER, "power"),
    (ENT_MPPT2_VOLTAGE, "voltage"),
    (ENT_MPPT2_CURRENT, "current"),
    (ENT_GRID_FREQUENCY, "frequency"),
    (ENT_PV_ENERGY_TODAY, "energy"),
    (ENT_PV_ENERGY_TOTAL, "energy"),
    (ENT_LOAD_ENERGY_TODAY, "energy"),
    (ENT_LOAD_ENERGY_TOTAL, "energy"),
    (ENT_IMPORT_ENERGY_TODAY, "energy"),
    (ENT_IMPORT_ENERGY_TOTAL, "energy"),
    (ENT_EXPORT_ENERGY_TODAY, "energy"),
    (ENT_EXPORT_ENERGY_TOTAL, "energy"),
)
ENTITY_KEYS: Final = tuple(key for key, _cls in INVERTER_FIELDS)
SETTING_KEYS: Final = (TIGO_MPPT1, TIGO_MPPT2)

# Vorschläge: Namen aus einer Modbus-Konfiguration für ZCS Azzurro HYD (siehe README).
# Eingetragen wird nur, was es in Home Assistant gibt.
SUGGESTIONS: Final[dict[str, str]] = {
    ENT_PV_POWER: "sensor.pv_power",
    ENT_INV_STATUS: "sensor.azzurro_status",
    ENT_MPPT1_POWER: "sensor.pv_power",
    ENT_MPPT1_VOLTAGE: "sensor.azzurro_pv1_spannung",
    ENT_MPPT1_CURRENT: "sensor.azzurro_pv1_strom",
    ENT_MPPT2_POWER: "sensor.azzurro_pv2_leistung",
    ENT_MPPT2_VOLTAGE: "sensor.azzurro_pv2_spannung",
    ENT_MPPT2_CURRENT: "sensor.azzurro_pv2_strom",
    ENT_GRID_FREQUENCY: "sensor.azzurro_netz_frequenz",
    ENT_PV_ENERGY_TODAY: "sensor.pv_generation_today",
    ENT_PV_ENERGY_TOTAL: "sensor.pv_generation_total",
    ENT_LOAD_ENERGY_TODAY: "sensor.azzurro_hausverbrauch_heute",
    ENT_LOAD_ENERGY_TOTAL: "sensor.azzurro_hausverbrauch_gesamt",
    ENT_IMPORT_ENERGY_TODAY: "sensor.azzurro_netzbezug_heute",
    ENT_IMPORT_ENERGY_TOTAL: "sensor.azzurro_netzbezug_gesamt",
    ENT_EXPORT_ENERGY_TODAY: "sensor.azzurro_netzeinspeisung_heute",
    ENT_EXPORT_ENERGY_TOTAL: "sensor.azzurro_netzeinspeisung_gesamt",
}
