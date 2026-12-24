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
    "ent_grid_import_total": (
        ("Netzzähler: Bezug gesamt", "Grid meter: import total"),
        (
            "Zählerstand in kWh am Hausanschluss, etwa MT6910 Total_in. Für Netzbezug, Autarkie.",
            "Meter reading in kWh at the grid connection, e.g. MT6910 Total_in. For import and self-sufficiency.",
        ),
    ),
    "ent_grid_export_total": (
        ("Netzzähler: Einspeisung gesamt", "Grid meter: export total"),
        (
            "Zählerstand in kWh, etwa MT6910 Total_out. Für Einspeisung, Eigenverbrauch und Ersparnis.",
            "Meter reading in kWh, e.g. MT6910 Total_out. For export, self-consumption and savings.",
        ),
    ),
}
MODBUS_FIELDS: dict[str, tuple[T, T]] = {
    "host": (
        ("Adresse des Wechselrichters", "Inverter address"),
        (
            "IP-Adresse oder Name für Modbus TCP, etwa 192.168.20.20. Leer: Solar liest Sensoren, die es schon gibt.",
            "IP address or host name for Modbus TCP. Empty: Solar reads existing sensors.",
        ),
    ),
    "port": (("Port", "Port"), ("Meist 502.", "Usually 502.")),
    "unit_id": (("Modbus-Adresse (Slave)", "Modbus unit id"), ("Meist 1.", "Usually 1.")),
}
ANHAENGEN_FIELDS: dict[str, tuple[T, T]] = {
    "quelle": (
        ("Älterer Zähler", "Older meter"),
        ("Statistik, deren Stunden übernommen werden.", "Statistics whose hours are copied."),
    ),
    "ziel": (("Zähler in Solar", "Meter in Solar"), ("Erzeugung oder ein gewählter Zähler für Netz, Akku oder Wallbox.", "Generation or a chosen meter for grid, battery or wallbox.")),
}
ANHAENGEN_FIELDS["ab"] = (
    ("Nur Stunden ab", "Only hours from"),
    (
        "Leer: alles vor dem Ziel. Sonst nur ab diesem Tag, etwa wenn der Zähler vorher nur einen Teil gemessen hat.",
        "Empty: everything before the target. Otherwise only from this day, e.g. if the meter measured only a part before.",
    ),
)
REPARIEREN_FIELDS: dict[str, tuple[T, T]] = {
    "statistik": (("Zähler", "Meter"), ("", "")),
    "max_pro_stunde": (
        ("Höchstens pro Stunde", "Maximum per hour"),
        (
            "Mehr Zuwachs in einer Stunde gilt als Lesefehler. Etwas über der Spitzenleistung der Anlage wählen (bei 10 kWp etwa 15 kWh).",
            "More increase within one hour counts as a read error. Choose a bit above the peak power of the system (about 15 kWh for 10 kWp).",
        ),
    ),
}
ANLAGE_FIELDS: dict[str, tuple[T, T]] = {
    "anlagenleistung_kwp": (
        ("Anlagenleistung", "System size"),
        ("Spitzenleistung der Module in kWp, für den Ertrag je kWp. 0: keine Angabe.", "Peak power of the modules in kWp, for the yield per kWp. 0: not set."),
    ),
    "ent_akku_laden": (
        ("Akku geladen (Zähler)", "Battery charged (meter)"),
        ("Gesamtzähler in kWh, etwa „total charge“ des Marstek. Leer: ohne Akku.", "Total meter in kWh, e.g. Marstek “total charge”. Empty: no battery."),
    ),
    "ent_akku_entladen": (
        ("Akku entladen (Zähler)", "Battery discharged (meter)"),
        ("Gesamtzähler in kWh, etwa „total discharge“ des Marstek.", "Total meter in kWh, e.g. Marstek “total discharge”."),
    ),
    "ent_wallbox_energie": (
        ("Wallbox geladen (Zähler)", "Wallbox energy (meter)"),
        ("Gesamtzähler der Wallbox in kWh. Leer: ohne Wallbox.", "Total wallbox meter in kWh. Empty: no wallbox."),
    ),
}
FLAECHE_FIELDS: dict[str, tuple[T, T]] = {
    "zweite_flaeche_paneele": (
        ("Paneele auf dieser Fläche", "Panels on this roof area"),
        ("Etwa die auf der Nordseite. Leer: alle Paneele eines Strings werden miteinander verglichen.", "For example those facing north. Empty: all panels of a string are compared with each other."),
    ),
    "zweite_flaeche_name": (
        ("Name der Fläche", "Name of the area"),
        ("Steht in Vergleich und Auswertung.", "Shown in comparison and analysis."),
    ),
}
HAUSBILD_FIELDS: dict[str, tuple[T, T]] = {
    "hausbild": (
        ("Hausbild zeigen", "Show the house picture"),
        ("Aus: Oben steht wieder nur der Satz zur Lage.", "Off: only the status sentence is shown at the top."),
    ),
    "ent_grid_power": (
        ("Leistung am Netzanschluss", "Power at the grid connection"),
        ("Bezug und Einspeisung in einem Sensor, in W oder kW. Daraus rechnet Solar auch den Verbrauch des Hauses.", "Import and export in one sensor, in W or kW. Solar also derives the house consumption from it."),
    ),
    "grid_sign": (("Vorzeichen am Netzanschluss", "Sign at the grid connection"), ("", "")),
    "ent_battery_power": (
        ("Leistung des Akkus", "Battery power"),
        ("Laden und Entladen in einem Sensor. Leer: ohne Akku.", "Charging and discharging in one sensor. Empty: no battery."),
    ),
    "battery_sign": (("Vorzeichen des Akkus", "Sign of the battery"), ("", "")),
    "ent_battery_soc": (("Ladestand des Akkus", "Battery state of charge"), ("In Prozent.", "In percent.")),
    "ent_wallbox_power": (
        ("Leistung der Wallbox", "Wallbox power"),
        ("Leer: ohne Auto.", "Empty: no car."),
    ),
}
SELECTOR: dict[str, dict[str, T]] = {
    "grid_sign": {
        "import_positive": ("Positiv bedeutet Bezug aus dem Netz", "Positive means import from the grid"),
        "export_positive": ("Positiv bedeutet Einspeisung", "Positive means export"),
    },
    "battery_sign": {
        "discharge_positive": ("Positiv bedeutet Entladen", "Positive means discharging"),
        "charge_positive": ("Positiv bedeutet Laden", "Positive means charging"),
    },
}
OPTION_FIELDS: dict[str, tuple[T, T]] = {
    "anschaffungskosten": (
        ("Anschaffungskosten", "Purchase cost"),
        ("Für „Amortisation“. 0: keine Angabe.", "For “Payback”. 0: not set."),
    ),
    "ersparnis_startwert": (
        ("Ersparnis vor der Aufzeichnung", "Savings before recording"),
        (
            "Was die Anlage gespart hat, bevor Home Assistant die Erzeugung aufgezeichnet hat.",
            "Savings before Home Assistant recorded the generation.",
        ),
    ),
    "preise": (
        ("Strompreise", "Electricity prices"),
        (
            "Eine Zeile je Preiswechsel: Datum, Bezugspreis und Einspeisevergütung in Cent je kWh, etwa „01.05.2023 32,5 8,2“. Die erste Zeile ist der Start der Rechnung. Gerechnet wird rückwirkend aus der Statistik.",
            "One line per price change: date, purchase price and feed-in tariff in cents per kWh, e.g. “01.05.2023 32.5 8.2”. The first line starts the calculation, which runs back over the statistics.",
        ),
    ),
}

_MODBUS_STEP = {
    "title": ("Wechselrichter", "Inverter"),
    "description": (
        "Solar liest den ZCS Azzurro HYD selbst per Modbus TCP. Die Modbus-YAML ist danach nicht mehr nötig; ein Reparaturhinweis zieht Verlauf und Statistik auf die neuen Entitäten um.",
        "Solar reads the ZCS Azzurro HYD itself via Modbus TCP. The Modbus YAML is no longer needed; a repair moves history and statistics to the new entities.",
    ),
    "fields": "modbus",
}
_SOURCES_STEP = {
    "title": ("Quellen", "Sources"),
    "description": (
        "Alles ist freiwillig; was fehlt, lässt Solar weg. Die Tigo-Optimierer findet Solar selbst, wenn tigo_rs485 eingerichtet ist. Ohne Modbus stehen hier auch die Sensoren des Wechselrichters; ist der Energy Hub eingerichtet, ist seine Auswahl schon eingetragen.",
        "Everything is optional; Solar leaves out what is missing. Tigo optimizers are found automatically when tigo_rs485 is set up. Without Modbus the inverter sensors are listed here too; if Energy Hub is set up, its selection is already filled in.",
    ),
    "fields": "sources",
}
CONFIG: dict[str, Any] = {
    "step": {
        "user": _MODBUS_STEP,
        "quellen": _SOURCES_STEP,
        "reconfigure": _MODBUS_STEP,
        "reconfigure_quellen": _SOURCES_STEP,
    },
    "error": {
        "nothing_selected": (
            "Gib die Adresse des Wechselrichters an, wähle einen Sensor oder richte zuerst tigo_rs485 ein.",
            "Enter the inverter address, select a sensor or set up tigo_rs485 first.",
        ),
        "cannot_connect": (
            "Der Wechselrichter antwortet nicht. Adresse, Port und Modbus-Adresse prüfen.",
            "The inverter does not answer. Check address, port and unit id.",
        ),
        "in_use": (
            "Diese Adresse nutzt schon eine andere Integration mit anderen Einstellungen.",
            "Another integration already uses this address with different settings.",
        ),
    },
    "abort": {
        "already_configured": ("Solar ist schon eingerichtet.", "Solar is already configured."),
        "single_instance_allowed": (
            "Solar ist schon eingerichtet.",
            "Solar is already configured.",
        ),
        "reconfigure_successful": (
            "Die Einstellungen wurden geändert.",
            "The settings were changed.",
        ),
    },
}
OPTIONS: dict[str, Any] = {
    "step": {
        "init": {
            "title": ("Einstellungen", "Settings"),
            "menu_options": {
                "ersparnis": ("Strompreise und Ersparnis", "Prices and savings"),
                "anlage": ("Anlagenleistung, Akku und Wallbox", "System size, battery and wallbox"),
                "hausbild": ("Hausbild mit Live-Werten", "House picture with live values"),
                "flaeche": ("Zweite Dachfläche (Nordseite)", "Second roof area (north side)"),
                "anhaengen": ("Ältere Zählerstatistik anhängen", "Append older meter statistics"),
                "reparieren": ("Zählerstatistik reparieren", "Repair meter statistics"),
            },
        },
        "anhaengen": {
            "title": ("Ältere Zählerstatistik anhängen", "Append older meter statistics"),
            "description": (
                "Kopiert die Stundenwerte eines früheren Zählers (etwa eines alten Sensors des Wechselrichters) vor den Anfang des gewählten Zählers und schließt die Summen lückenlos an. Danach reicht im Energie-Dashboard der eine Zähler. Übernommen wird nur, was vor der ersten Stunde des Ziels liegt; doppelt ausführen schadet nicht. Schreibt in die Datenbank: vorher ein Backup anlegen. Die alte Statistik bleibt stehen und lässt sich unter Entwicklerwerkzeuge → Statistik löschen.",
                "Copies the hourly values of an earlier meter in front of the chosen meter and joins the sums without a gap. Afterwards the energy dashboard needs only that one meter. Only hours before the target's first hour are copied; running it twice does no harm. Writes to the database: make a backup first. The old statistics stay and can be deleted under Developer tools → Statistics.",
            ),
            "fields": "anhaengen",
        },
        "reparieren": {
            "title": ("Zählerstatistik reparieren", "Repair meter statistics"),
            "description": (
                "Sucht Stunden, in denen die Summe eines Zählers unmöglich springt. Das passiert, wenn ein Zähler kurz 0 oder Unsinn meldet: Home Assistant hält das für einen Zählerwechsel und bucht danach den ganzen Zählerstand noch einmal. Vor dem Ändern zeigt der nächste Schritt, was gefunden wurde.",
                "Looks for hours in which the sum of a meter jumps impossibly. This happens when a meter briefly reports 0 or garbage: Home Assistant takes it for a meter change and books the whole reading again. The next step shows what was found before anything changes.",
            ),
            "fields": "reparieren",
        },
        "reparieren_ok": {
            "title": ("Ausreißer korrigieren?", "Correct outliers?"),
            "description": (
                "{anzahl} Stunden in {statistik} mit zusammen {zuviel} kWh zu viel. Die größten:\n{beispiele}\n\nMit „Absenden“ werden die Summen in einem Rutsch korrigiert; das kann ein bis zwei Minuten dauern. Schreibt in die Datenbank: vorher ein Backup anlegen. Die Kurve im Verlauf bleibt, nur die Mengen im Energie-Dashboard ändern sich.",
                "{anzahl} hours in {statistik} with {zuviel} kWh too much in total. The largest:\n{beispiele}\n\nSubmitting corrects the sums in one go; this can take a minute or two. Writes to the database: make a backup first. The history curve stays, only the amounts in the energy dashboard change.",
            ),
        },
        "anlage": {
            "title": ("Anlagenleistung, Akku und Wallbox", "System size, battery and wallbox"),
            "description": (
                "Für den Reiter „Ertrag“: Ertrag je kWp, Anteil des Akkus an der Ersparnis (Entladen × Bezugspreis − Laden × Vergütung) und Solaranteil der Wallbox (je Stunde geschätzt aus dem Anteil des Hausverbrauchs, der aus der Anlage kam).",
                "For the “Yield” tab: yield per kWp, the battery’s share of the savings (discharge × price − charge × tariff) and the solar share of the wallbox (estimated hour by hour from the share of house consumption covered by the system).",
            ),
            "fields": "anlage",
        },
        "flaeche": {
            "title": ("Zweite Dachfläche", "Second roof area"),
            "description": (
                "Paneele mit anderer Ausrichtung liefern auch ohne Fehler weniger. Hier gewählte Paneele vergleicht Solar nur untereinander, alle anderen ebenso. Das gilt für Kacheln, Vergleich, Auswertung und den Sensor „Schwächstes Paneel“.",
                "Panels facing another direction yield less without any fault. Solar compares the panels chosen here only with each other, and likewise all others. This applies to tiles, comparison, analysis and the “Weakest panel” sensor.",
            ),
            "fields": "flaeche",
        },
        "hausbild": {
            "title": ("Hausbild mit Live-Werten", "House picture with live values"),
            "description": (
                "Das Bild oben im Reiter „Jetzt“ zeigt Dach, Haus, Netz, Akku und Auto. Vorgeschlagen ist die Auswahl des Energy Hub, falls er eingerichtet ist. Was leer bleibt, fehlt im Bild.",
                "The picture at the top of the “Now” tab shows roof, house, grid, battery and car. The selection of the Energy Hub is suggested if it is set up. Empty fields are left out of the picture.",
            ),
            "fields": "hausbild",
        },
        "ersparnis": {
            "title": ("Ersparnis", "Savings"),
            "description": (
                "Ersparnis = Eigenverbrauch × Bezugspreis + Einspeisung × Vergütung, je Zeitraum mit dem Preis, der damals galt.",
                "Savings = self-consumption × purchase price + export × feed-in tariff, per period with the price valid then.",
            ),
            "fields": "options",
        },
    },
    "error": {
        "preis_zeile": (
            "Zeile {zeile} ist nicht lesbar. Form: TT.MM.JJJJ Bezugspreis Vergütung (Cent).",
            "Line {zeile} cannot be read. Format: DD.MM.YYYY price tariff (cents).",
        ),
        "preis_doppelt": ("Ein Datum steht doppelt.", "A date appears twice."),
        "gleich": ("Quelle und Ziel sind gleich.", "Source and target are the same."),
        "beschaeftigt": (
            "Die Datenbank arbeitet noch frühere Aufträge ab. In ein paar Minuten noch einmal versuchen.",
            "The database is still working through earlier jobs. Try again in a few minutes.",
        ),
        "keine_ausreisser": (
            "Keine Ausreißer gefunden.",
            "No outliers found.",
        ),
        "nichts_davor": (
            "Die Quelle hat keine Stunden vor dem Anfang des Ziels.",
            "The source has no hours before the start of the target.",
        ),
    },
    "abort": {
        "angehaengt": (
            "{anzahl} Stunden aus {quelle} hängen jetzt vor {ziel}. Im Energie-Dashboard nur noch {ziel} eintragen.",
            "{anzahl} hours from {quelle} now precede {ziel}. Keep only {ziel} in the energy dashboard.",
        ),
        "beschaeftigt": (
            "Die Datenbank arbeitet noch frühere Aufträge ab. In ein paar Minuten noch einmal versuchen.",
            "The database is still working through earlier jobs. Try again in a few minutes.",
        ),
        "repariert": (
            "{anzahl} Stunden in {statistik} korrigiert. Das Energie-Dashboard zeigt es nach dem Neuladen der Seite.",
            "{anzahl} hours in {statistik} corrected. The energy dashboard shows it after reloading the page.",
        ),
        "kein_ziel": (
            "Es gibt noch keinen Gesamtzähler in Solar.",
            "Solar has no total meter yet.",
        ),
        "keine_paneele": (
            "Solar findet gerade keine Optimierer. Gebraucht wird die Integration tigo_rs485.",
            "Solar cannot find any optimizers right now. The tigo_rs485 integration is required.",
        ),
    },
}
DEVICE: dict[str, T] = {
    "anlage": ("PV-Anlage", "PV system"),
    "wechselrichter": ("Wechselrichter", "Inverter"),
}
_PERIODS: dict[str, T] = {
    "heute": ("heute", "today"),
    "monat": ("Monat", "month"),
    "jahr": ("Jahr", "year"),
}
_MENGEN: dict[str, T] = {
    "erzeugung": ("Erzeugung", "Generation"),
    "netzbezug": ("Netzbezug", "Grid import"),
    "einspeisung": ("Einspeisung", "Grid export"),
    "eigenverbrauch": ("Eigenverbrauch", "Self-consumption"),
    "eigenverbrauchsquote": ("Eigenverbrauchsquote", "Self-consumption rate"),
    "autarkie": ("Autarkie", "Self-sufficiency"),
    "verbrauch": ("Verbrauch", "Consumption"),
}
WR: dict[str, T] = {
    "status": ("Statuscode", "Status code"),
    "netz_frequenz": ("Netzfrequenz", "Grid frequency"),
    "pv1_spannung": ("PV1 Spannung", "PV1 voltage"),
    "pv1_strom": ("PV1 Strom", "PV1 current"),
    "pv1_leistung": ("PV1 Leistung", "PV1 power"),
    "pv2_spannung": ("PV2 Spannung", "PV2 voltage"),
    "pv2_strom": ("PV2 Strom", "PV2 current"),
    "pv2_leistung": ("PV2 Leistung", "PV2 power"),
    "pv_leistung": ("PV-Leistung", "PV power"),
    "erzeugung_heute": ("Erzeugung heute", "Generation today"),
    "erzeugung_gesamt": ("Erzeugung gesamt", "Generation total"),
    "hausverbrauch_heute": ("Hausverbrauch heute", "House consumption today"),
    "hausverbrauch_gesamt": ("Hausverbrauch gesamt", "House consumption total"),
    "netzbezug_heute": ("Netzbezug heute", "Grid import today"),
    "netzbezug_gesamt": ("Netzbezug gesamt", "Grid import total"),
    "netzeinspeisung_heute": ("Einspeisung heute", "Grid export today"),
    "netzeinspeisung_gesamt": ("Einspeisung gesamt", "Grid export total"),
}
ENTITIES: dict[str, dict[str, T]] = {
    "sensor": {
        "optimierer": ("Optimierer gemeldet", "Optimizers reporting"),
        "schwaechstes_paneel": ("Schwächstes Paneel", "Weakest panel"),
        "status": ("Status des Wechselrichters", "Inverter status"),
        **{f"wr_{k}": v for k, v in WR.items()},
        **{
            f"{m}_{p}": (f"{mv[0]} {pv[0]}", f"{mv[1]} {pv[1]}")
            for m, mv in _MENGEN.items()
            for p, pv in _PERIODS.items()
        },
        "ersparnis_heute": ("Ersparnis heute", "Savings today"),
        "ersparnis_jahr": ("Ersparnis Jahr", "Savings year"),
        "ersparnis_gesamt": ("Ersparnis gesamt", "Savings total"),
        "amortisation": ("Amortisation", "Payback"),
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
ISSUES: dict[str, Any] = {
    "azzurro_yaml_aktiv": {
        "title": ("Modbus-YAML des Wechselrichters entfernen", "Remove the inverter Modbus YAML"),
        "description": (
            "Solar liest den Wechselrichter jetzt selbst. {count} Sensoren kommen noch aus der Modbus-YAML (`modbus:` → `azzurro_hyd`). Vorher ein Backup anlegen. Dann den Abschnitt `azzurro_hyd` aus der YAML entfernen und Home Assistant neu starten. Die alten Entitäten **nicht** von Hand löschen: danach bietet Solar an, ihren Verlauf zu übernehmen.",
            "Solar now reads the inverter itself. {count} sensors still come from the Modbus YAML (`modbus:` → `azzurro_hyd`). Make a backup first. Then remove the `azzurro_hyd` section and restart Home Assistant. Do **not** delete the old entities by hand: Solar then offers to take over their history.",
        ),
    },
    "umzug": {
        "title": ("Verlauf auf Solar übernehmen", "Move history to Solar"),
        "fix_flow": {
            "step": {
                "confirm": {
                    "title": ("Verlauf übernehmen", "Move history"),
                    "description": (
                        "Solar übernimmt Verlauf und Statistik dieser Entitäten und entfernt die alten Einträge und Helfer:\n\n{liste}\n\nAutomationen, Templates, Dashboards, das Energie-Dashboard und der Energy Hub zeigen danach noch auf alte IDs, wo sich die ID ändert. Diese Stellen bitte von Hand umstellen.",
                        "Solar takes over history and statistics of these entities and removes the old entries and helpers:\n\n{liste}\n\nAutomations, templates, dashboards, the energy dashboard and Energy Hub still point to old IDs where the ID changes. Please change them by hand.",
                    ),
                }
            },
            "abort": {
                "yaml_aktiv": (
                    "Die Modbus-YAML liefert noch Werte. Erst entfernen und neu starten.",
                    "The Modbus YAML still delivers values. Remove it and restart first.",
                ),
                "not_loaded": ("Solar ist nicht geladen.", "Solar is not loaded."),
            },
        },
    },
}
EXCEPTIONS: dict[str, T] = {}


def pick(value: Any, lang: int) -> Any:
    """Wählt aus (deutsch, englisch) rekursiv eine Sprache."""
    if isinstance(value, tuple):
        return value[lang]
    if isinstance(value, dict):
        return {k: pick(v, lang) for k, v in value.items()}
    return value


def _fields(kind: str, lang: int) -> tuple[dict[str, str], dict[str, str]]:
    source = {
        "modbus": MODBUS_FIELDS,
        "sources": FIELDS,
        "options": OPTION_FIELDS,
        "anlage": ANLAGE_FIELDS,
        "hausbild": HAUSBILD_FIELDS,
        "flaeche": FLAECHE_FIELDS,
        "anhaengen": ANHAENGEN_FIELDS,
        "reparieren": REPARIEREN_FIELDS,
    }[kind]
    data = {k: v[0][lang] for k, v in source.items()}
    desc = {k: v[1][lang] for k, v in source.items() if v[1][lang]}
    return data, desc


def _steps(section: dict[str, Any], lang: int) -> dict[str, Any]:
    out = pick({k: v for k, v in section.items()}, lang)
    for step_id, step in section["step"].items():
        if "fields" not in step:
            continue
        kind = step["fields"]
        del out["step"][step_id]["fields"]
        out["step"][step_id]["data"], out["step"][step_id]["data_description"] = _fields(kind, lang)
    return out


def build(lang: int) -> dict[str, Any]:
    entity = {p: {k: {"name": v[lang]} for k, v in e.items()} for p, e in ENTITIES.items()}
    for platform, keys in STATES.items():
        for key, states in keys.items():
            entity[platform][key]["state"] = {s: v[lang] for s, v in states.items()}
    out: dict[str, Any] = {
        "config": _steps(CONFIG, lang),
        "options": _steps(OPTIONS, lang),
        "device": {k: {"name": v[lang]} for k, v in DEVICE.items()},
        "entity": entity,
        "selector": {k: {"options": pick(v, lang)} for k, v in SELECTOR.items()},
        "issues": pick(ISSUES, lang),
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
