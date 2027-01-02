"""Konstanten der Integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "solar"
VERSION: Final = "0.5.3"
SCAN_INTERVAL: Final = timedelta(seconds=10)
# Zähler und Ersparnis aus der Langzeitstatistik: so oft neu gerechnet
BILANZ_INTERVAL: Final = timedelta(minutes=5)

PANEL_URL: Final = "solar"
PANEL_TITLE: Final = "Azzurro Solar"
PANEL_ICON: Final = "mdi:solar-power-variant-outline"
STATIC_URL: Final = "/solar_static"

STORE_VERSION: Final = 1
STORE_KEY: Final = f"{DOMAIN}.daten"
ZAEHLER_STORE_KEY: Final = f"{DOMAIN}.zaehler"

# Modbus des Wechselrichters (ZCS Azzurro HYD); ohne Adresse liest Solar nur Entitäten
CONF_HOST: Final = "host"
CONF_PORT: Final = "port"
CONF_UNIT_ID: Final = "unit_id"
DEFAULT_PORT: Final = 502
DEFAULT_UNIT_ID: Final = 1

# Netzzähler (Gesamtzähler in kWh) für Bezug und Einspeisung in der Bilanz
ENT_GRID_IMPORT: Final = "ent_grid_import_total"
ENT_GRID_EXPORT: Final = "ent_grid_export_total"
GRID_KEYS: Final = (ENT_GRID_IMPORT, ENT_GRID_EXPORT)
# Vorschläge für den Netzzähler, der erste vorhandene gilt
GRID_SUGGESTIONS: Final[dict[str, tuple[str, ...]]] = {
    ENT_GRID_IMPORT: ("sensor.netz_bezug_gesamt", "sensor.stromverbrauch_haus_mt6910_total_in"),
    ENT_GRID_EXPORT: (
        "sensor.netz_einspeisung_gesamt",
        "sensor.stromverbrauch_haus_mt6910_total_out",
    ),
}

# Optionen für die Ersparnis
OPT_KOSTEN: Final = "anschaffungskosten"
OPT_STARTWERT: Final = "ersparnis_startwert"
OPT_PREISE: Final = "preise"
OPT_KWP: Final = "anlagenleistung_kwp"
OPT_AKKU_LADEN: Final = "ent_akku_laden"
OPT_AKKU_ENTLADEN: Final = "ent_akku_entladen"
OPT_WALLBOX: Final = "ent_wallbox_energie"
ZUSATZ_KEYS: Final = (OPT_AKKU_LADEN, OPT_AKKU_ENTLADEN, OPT_WALLBOX)
# Vorschläge: erster Zähler mit Statistik, dessen ID alle Wörter einer Gruppe enthält
ZUSATZ_VORSCHLAG: Final[dict[str, tuple[tuple[str, ...], ...]]] = {
    OPT_AKKU_LADEN: (("marstek", "total_charg"), ("battery", "charge", "total")),
    OPT_AKKU_ENTLADEN: (("marstek", "total_discharg"), ("battery", "discharge", "total")),
    OPT_WALLBOX: (
        ("go_echarger", "eto"),
        ("go_e", "total"),
        ("go_echarger", "energy"),
        ("wallbox", "total"),
    ),
}

# Zweite Dachfläche (etwa Nordseite): ihre Paneele werden nur untereinander verglichen
OPT_FLAECHE_NAME: Final = "zweite_flaeche_name"
OPT_FLAECHE_PANEELE: Final = "zweite_flaeche_paneele"
FLAECHE_NAME: Final = "Nordseite"

# Hausbild im Panel: Live-Sensoren. Die Schlüssel heißen wie im Energy Hub, damit dessen
# Auswahl gilt, solange hier nichts gespeichert ist.
OPT_HAUSBILD: Final = "hausbild"
# Vorzeichen: die erste Möglichkeit ist der Standard
HAUS_VORZEICHEN: Final[dict[str, tuple[str, str]]] = {
    "grid_sign": ("import_positive", "export_positive"),
    "battery_sign": ("discharge_positive", "charge_positive"),
}
# Sensor → zugehöriges Vorzeichen; Reihenfolge wie im Formular: Netz, Akku, Ladestand, Wallbox
HAUS_ENTITAETEN: Final[dict[str, str | None]] = {
    "ent_grid_power": "grid_sign",
    "ent_battery_power": "battery_sign",
    "ent_battery_soc": None,
    "ent_wallbox_power": None,
}
HAUS_VORSCHLAG: Final[dict[str, tuple[str, ...]]] = {
    "ent_grid_power": ("sensor.netz_leistung",),
    "ent_battery_power": ("sensor.marstek_venus_3_ac_power",),
    "ent_battery_soc": ("sensor.marstek_venus_3_battery_soc",),
    "ent_wallbox_power": (
        "sensor.go_echarger_250562_nrg_12",
        "sensor.go_echarger_250562_power_total",
    ),
}

ISSUE_YAML: Final = "azzurro_yaml_aktiv"
ISSUE_UMZUG: Final = "umzug"

# Helfer (Verbrauchszähler) aus der Anlage des Nutzers, die Solar ersetzt:
# alte Entitäts-ID → Schlüssel der Solar-Entität, die den Verlauf übernimmt (None: entfällt,
# weil es denselben Wert schon gibt, hier „Erzeugung heute“ vom Wechselrichter).
LEGACY_HELPERS: Final[dict[str, str | None]] = {
    "sensor.statistik_solarstrom_monatlich": "erzeugung_monat",
    "sensor.statistik_solarstrom_jahrlich": "erzeugung_jahr",
    "sensor.statistik_solarstrom_taglich": None,
}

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

ENT_FROM_AZZURRO: Final[dict[str, str]] = {
    # Feld der Einrichtung → Schlüssel des Registers, wenn Solar selbst per Modbus liest
    ENT_PV_POWER: "pv_leistung",
    ENT_INV_STATUS: "status",
    ENT_MPPT1_POWER: "pv1_leistung",
    ENT_MPPT1_VOLTAGE: "pv1_spannung",
    ENT_MPPT1_CURRENT: "pv1_strom",
    ENT_MPPT2_POWER: "pv2_leistung",
    ENT_MPPT2_VOLTAGE: "pv2_spannung",
    ENT_MPPT2_CURRENT: "pv2_strom",
    ENT_GRID_FREQUENCY: "netz_frequenz",
    ENT_PV_ENERGY_TODAY: "erzeugung_heute",
    ENT_PV_ENERGY_TOTAL: "erzeugung_gesamt",
    ENT_LOAD_ENERGY_TODAY: "hausverbrauch_heute",
    ENT_LOAD_ENERGY_TOTAL: "hausverbrauch_gesamt",
    ENT_IMPORT_ENERGY_TODAY: "netzbezug_heute",
    ENT_IMPORT_ENERGY_TOTAL: "netzbezug_gesamt",
    ENT_EXPORT_ENERGY_TODAY: "netzeinspeisung_heute",
    ENT_EXPORT_ENERGY_TOTAL: "netzeinspeisung_gesamt",
}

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

# Statistik reparieren: mehr als so viel kWh in einer Stunde gilt als Lesefehler
MAX_PRO_STUNDE: Final = 20
