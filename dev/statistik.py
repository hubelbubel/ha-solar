"""Websocket-Anfragen für den Sandkasten: Anordnung auf dem Dach und erfundene Statistik für 6 Tage.

Gibt eine JSON-Liste aus (`ws_befehle` in dev/sandbox.json). Stundenwerte genügen: Fehlen
5-Minuten-Werte, nimmt das Panel ganze Stunden.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import math
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Europe/Berlin")
TAGE = 6
DACH = {
    **{f"A{n}": [n - 1, 2] for n in (1, 2, 3)},
    **{f"A{n}": [n - 1, 0] for n in (4, 5, 6, 7)},
    **{f"A{n}": [4 + (n - 8) // 2, 2 + (n - 8) % 2] for n in range(8, 14)},
    **{f"A{n}": [n - 11, 5] for n in (14, 15, 16)},
}


def leistung(stunde: datetime, nummer: int, jetzt: datetime) -> float:
    """Glockenkurve zwischen 8 und 17 Uhr, je Tag anders stark; A13 nachmittags im Schatten."""
    if not 8 <= stunde.hour < 17:
        return 0.0
    tag = (jetzt.date() - stunde.date()).days
    watt = (150 + 40 * (tag % 3)) * math.sin(math.pi * (stunde.hour - 7.5) / 9.5)
    if nummer == 13 and stunde.hour >= 13:
        watt *= 0.4
    return round(watt * (1 - (nummer % 4) * 0.02), 1)


def reihe(entity_id: str, einheit: str, klasse: str, werte: list[tuple[datetime, float]]) -> dict:
    return {
        "type": "recorder/import_statistics",
        "metadata": {
            "has_sum": False,
            "mean_type": 1,
            "name": None,
            "source": "recorder",
            "statistic_id": entity_id,
            "unit_class": klasse,
            "unit_of_measurement": einheit,
        },
        "stats": [{"start": t.isoformat(), "mean": v, "min": v, "max": v} for t, v in werte],
    }


def main() -> None:
    jetzt = datetime.now(ZONE).replace(minute=0, second=0, microsecond=0)
    beginn = (jetzt - timedelta(days=TAGE)).replace(hour=0)
    stunden = []
    while beginn < jetzt:
        stunden.append(beginn)
        beginn += timedelta(hours=1)
    befehle: list[dict] = [{"type": "solar/set_grid", "grid": DACH}]
    summe = {t: 0.0 for t in stunden}
    for nummer in range(1, 17):
        watt = [(t, leistung(t, nummer, jetzt)) for t in stunden]
        for t, w in watt:
            summe[t] += w
        name = f"sensor.panel_a{nummer}"
        volt = [(t, 38.0 if w else 0.0) for t, w in watt]
        ampere = [(t, round(w / 38, 2)) for t, w in watt]
        befehle += [
            reihe(f"{name}_power", "W", "power", watt),
            reihe(f"{name}_voltage_in", "V", "voltage", volt),
            reihe(f"{name}_current", "A", "electric_current", ampere),
        ]
    befehle.append(reihe("sensor.pv_power", "W", "power", list(summe.items())))
    print(json.dumps(befehle))


if __name__ == "__main__":
    main()
