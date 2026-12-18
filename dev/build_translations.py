#!/usr/bin/env python3
"""Erzeugt strings.json, translations/de.json und translations/en.json aus einer Quelle.

Aufruf (im Hauptordner):  python dev/build_translations.py
Texte nur hier ändern; die JSON-Dateien sind generiert. Jeder Text ist (deutsch, englisch).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DOMAIN = "solar"
ROOT = Path(__file__).parents[1] / "custom_components" / DOMAIN

T = tuple[str, str]

FIELDS: dict[str, tuple[T, T]] = {
    # Schlüssel: ((Name deutsch, englisch), (Hilfe deutsch, englisch))
    "ent_pv_power": (
        ("Leistung der PV-Anlage", "PV power"),
        (
            "Gesamtleistung in W oder kW. Leer: Summe der MPPTs.",
            "Total power in W or kW. Empty: sum of the MPPTs.",
        ),
    ),
    "ent_inv_status": (
        ("Status des Wechselrichters", "Inverter status"),
        (
            "Text oder Code; die Codes 0 bis 7 von ZCS Azzurro und Sofar werden übersetzt.",
            "Text or code; codes 0 to 7 of ZCS Azzurro and Sofar are translated.",
        ),
    ),
    "ent_mppt1_power": (
        ("MPPT 1: Leistung", "MPPT 1: power"),
        ("Leer: Spannung mal Strom.", "Empty: voltage times current."),
    ),
    "ent_mppt1_voltage": (("MPPT 1: Spannung", "MPPT 1: voltage"), ("", "")),
    "ent_mppt1_current": (("MPPT 1: Strom", "MPPT 1: current"), ("", "")),
    "ent_mppt2_power": (
        ("MPPT 2: Leistung", "MPPT 2: power"),
        ("Leer: Spannung mal Strom.", "Empty: voltage times current."),
    ),
    "ent_mppt2_voltage": (("MPPT 2: Spannung", "MPPT 2: voltage"), ("", "")),
    "ent_mppt2_current": (("MPPT 2: Strom", "MPPT 2: current"), ("", "")),
    "ent_grid_frequency": (("Netzfrequenz", "Grid frequency"), ("", "")),
    "ent_pv_energy_today": (
        ("Erzeugung heute", "Generation today"),
        ("Zähler des Wechselrichters in kWh.", "Inverter counter in kWh."),
    ),
    "ent_pv_energy_total": (("Erzeugung gesamt", "Generation total"), ("", "")),
    "ent_load_energy_today": (("Hausverbrauch heute", "House consumption today"), ("", "")),
    "ent_load_energy_total": (("Hausverbrauch gesamt", "House consumption total"), ("", "")),
    "ent_import_energy_today": (("Netzbezug heute", "Grid import today"), ("", "")),
    "ent_import_energy_total": (("Netzbezug gesamt", "Grid import total"), ("", "")),
    "ent_export_energy_today": (("Einspeisung heute", "Grid export today"), ("", "")),
    "ent_export_energy_total": (("Einspeisung gesamt", "Grid export total"), ("", "")),
    "tigo_string_mppt1": (
        ("Tigo-String an MPPT 1", "Tigo string on MPPT 1"),
        (
            "Name des Strings wie in tigo_rs485, zum Beispiel A. Leer: ein einziger String gehört zu MPPT 1.",
            "String name as in tigo_rs485, e.g. A. Empty: a single string belongs to MPPT 1.",
        ),
    ),
    "tigo_string_mppt2": (("Tigo-String an MPPT 2", "Tigo string on MPPT 2"), ("", "")),
}
CONFIG: dict[str, Any] = {
    "step": {
        "user": {
            "title": ("PV-Anlage einrichten", "Set up PV system"),
            "description": (
                "Alles ist freiwillig; was fehlt, lässt das Panel weg. Die Tigo-Optimierer findet Solar selbst, wenn tigo_rs485 eingerichtet ist. Ist der Energy Hub eingerichtet, ist seine Auswahl schon eingetragen.",
                "Everything is optional; the panel leaves out what is missing. Tigo optimizers are found automatically when tigo_rs485 is set up. If Energy Hub is set up, its selection is already filled in.",
            ),
        },
        "reconfigure": {"title": ("Sensoren ändern", "Change sensors")},
    },
    "error": {
        "nothing_selected": (
            "Wähle mindestens einen Sensor des Wechselrichters oder richte zuerst tigo_rs485 ein.",
            "Select at least one inverter sensor or set up tigo_rs485 first.",
        )
    },
    "abort": {
        "already_configured": ("Solar ist schon eingerichtet.", "Solar is already configured."),
        "single_instance_allowed": (
            "Solar ist schon eingerichtet.",
            "Solar is already configured.",
        ),
        "reconfigure_successful": ("Die Auswahl wurde geändert.", "The selection was changed."),
    },
}
DEVICE: dict[str, T] = {"anlage": ("PV-Anlage", "PV system")}
ENTITIES: dict[str, dict[str, T]] = {
    "sensor": {
        "optimierer": ("Optimierer gemeldet", "Optimizers reporting"),
        "schwaechstes_paneel": ("Schwächstes Paneel", "Weakest panel"),
        "status": ("Status des Wechselrichters", "Inverter status"),
    },
    "binary_sensor": {"problem": ("Problem", "Problem")},
}
STATES: dict[str, dict[str, dict[str, T]]] = {
    "sensor": {
        "status": {
            "wartet": ("Wartet", "Waiting"),
            "prueft": ("Prüft", "Checking"),
            "am_netz": ("Am Netz", "On grid"),
            "notstrom": ("Notstrom", "Backup"),
            "fehler_behebbar": ("Behebbarer Fehler", "Recoverable fault"),
            "fehler_dauerhaft": ("Dauerhafter Fehler", "Permanent fault"),
            "update": ("Update", "Update"),
            "selbstladung": ("Selbstladung", "Self charging"),
            "anderer": ("Anderer Zustand", "Other state"),
        }
    }
}
EXCEPTIONS: dict[str, T] = {}


def pick(value: Any, lang: int) -> Any:
    """Wählt aus (deutsch, englisch) rekursiv eine Sprache."""
    if isinstance(value, tuple):
        return value[lang]
    if isinstance(value, dict):
        return {k: pick(v, lang) for k, v in value.items()}
    return value


def build(lang: int) -> dict[str, Any]:
    config = pick(CONFIG, lang)
    for step in config["step"].values():
        step["data"] = {k: v[0][lang] for k, v in FIELDS.items()}
        step["data_description"] = {k: v[1][lang] for k, v in FIELDS.items() if v[1][lang]}
    entity = {p: {k: {"name": v[lang]} for k, v in e.items()} for p, e in ENTITIES.items()}
    for platform, keys in STATES.items():
        for key, states in keys.items():
            entity[platform][key]["state"] = {s: v[lang] for s, v in states.items()}
    out: dict[str, Any] = {
        "config": config,
        "device": {k: {"name": v[lang]} for k, v in DEVICE.items()},
        "entity": entity,
    }
    if EXCEPTIONS:
        out["exceptions"] = {k: {"message": v[lang]} for k, v in EXCEPTIONS.items()}
    return out


def main() -> None:
    dump = lambda d: json.dumps(d, ensure_ascii=False, indent=2) + "\n"
    (ROOT / "translations").mkdir(exist_ok=True)
    (ROOT / "strings.json").write_text(dump(build(1)))
    (ROOT / "translations" / "en.json").write_text(dump(build(1)))
    (ROOT / "translations" / "de.json").write_text(dump(build(0)))


if __name__ == "__main__":
    main()
