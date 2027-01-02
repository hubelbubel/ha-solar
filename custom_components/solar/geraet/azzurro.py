"""Register des ZCS Azzurro HYD (Modbus, Holding-Register) – ohne HA.

Adressen, Faktoren und Typen stammen aus der Modbus-YAML des Nutzers, die an der
Anlage lief. ``legacy`` ist die unique_id des Sensors in dieser YAML, ``entity_id`` die
neue ID in Solar. Beim Umzug wandert der Verlauf von der alten auf die neue ID.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

type Reader = Callable[[int, int], Awaitable[list[int]]]


@dataclass(frozen=True)
class Register:
    """Ein Wert des Wechselrichters."""

    key: str
    address: int
    words: int  # 1 = uint16, 2 = uint32 (hohes Wort zuerst)
    scale: float
    unit: str | None
    device_class: str | None
    state_class: str | None
    legacy: str | None  # unique_id in der Modbus-YAML
    precision: int = 0
    enabled: bool = True
    diagnostic: bool = False

    @property
    def entity_id(self) -> str:
        return f"sensor.azzurro_{self.key}"

    @property
    def counter(self) -> bool:
        return self.state_class == "total_increasing"

    @property
    def daily(self) -> bool:
        return self.key.endswith("_heute")


_W = ("W", "power", "measurement")
_V = ("V", "voltage", "measurement")
_A = ("A", "current", "measurement")
_KWH = ("kWh", "energy", "total_increasing")

REGISTERS: Final[tuple[Register, ...]] = (
    Register("status", 1028, 1, 1, None, None, None, "azzurro_status", diagnostic=True),
    Register("netz_frequenz", 1156, 1, 0.01, "Hz", "frequency", "measurement",
             "azzurro_grid_frequency", 2),
    Register("pv1_spannung", 1412, 1, 0.1, *_V, "azzurro_pv1_voltage", 1),
    Register("pv1_strom", 1413, 1, 0.01, *_A, "azzurro_pv1_current", 2),
    Register("pv1_leistung", 1414, 1, 10, *_W, "pv_power"),
    Register("pv2_spannung", 1415, 1, 0.1, *_V, "azzurro_pv2_voltage", 1, enabled=False),
    Register("pv2_strom", 1416, 1, 0.01, *_A, "azzurro_pv2_current", 2, enabled=False),
    Register("pv2_leistung", 1417, 1, 10, *_W, "azzurro_pv2_power", enabled=False),
    Register("erzeugung_heute", 1668, 2, 0.01, *_KWH, "pv_power_today", 2),
    Register("erzeugung_gesamt", 1670, 2, 0.1, *_KWH, "pv_power_total", 1),
    Register("hausverbrauch_heute", 1672, 2, 0.01, *_KWH, "azzurro_load_energy_today", 2),
    Register("hausverbrauch_gesamt", 1674, 2, 0.1, *_KWH, "azzurro_load_energy_total", 1),
    Register("netzbezug_heute", 1676, 2, 0.01, *_KWH, "azzurro_grid_import_today", 2),
    Register("netzbezug_gesamt", 1678, 2, 0.1, *_KWH, "azzurro_grid_import_total", 1),
    Register("netzeinspeisung_heute", 1680, 2, 0.01, *_KWH, "azzurro_grid_export_today", 2),
    Register("netzeinspeisung_gesamt", 1682, 2, 0.1, *_KWH, "azzurro_grid_export_total", 1),
)  # fmt: skip
REGISTERS_BY_KEY: Final = {r.key: r for r in REGISTERS}

# Gerechnet: PV1 + PV2. Neu, ohne Vorgänger in der YAML.
PV_LEISTUNG: Final = "pv_leistung"

# Lesen in vier Blöcken: (Startadresse, Anzahl Register)
BLOCKS: Final[tuple[tuple[int, int], ...]] = ((1028, 1), (1156, 1), (1412, 6), (1668, 16))

STATUS_ADDRESS: Final = 1028


def decode(raw: dict[int, int]) -> dict[str, float | None]:
    """Werte aus Rohregistern; fehlt ein Register, ist der Wert None."""
    out: dict[str, float | None] = {}
    for reg in REGISTERS:
        words = [raw.get(reg.address + i) for i in range(reg.words)]
        if any(w is None for w in words):
            out[reg.key] = None
            continue
        value = 0
        for word in words:
            value = (value << 16) | int(word or 0)
        out[reg.key] = round(value * reg.scale, max(reg.precision, 0))
    p1, p2 = out.get("pv1_leistung"), out.get("pv2_leistung")
    out[PV_LEISTUNG] = None if p1 is None and p2 is None else (p1 or 0) + (p2 or 0)
    return out


async def read_raw(read: Reader) -> dict[int, int]:
    """Liest alle Blöcke; ein Fehler bricht ab (der Aufrufer entscheidet, was dann gilt)."""
    raw: dict[int, int] = {}
    for start, count in BLOCKS:
        values = await read(start, count)
        raw.update({start + i: v for i, v in enumerate(values)})
    return raw


MAX_GESAMT_KWH: Final = 1_000_000.0  # mehr hat keine Hausanlage; darüber ist es ein Lesefehler
MAX_HEUTE_KWH: Final = 1_000.0
MAX_KW: Final = 40.0  # so schnell darf ein Zähler höchstens steigen
SPIEL_KWH: Final = 1.0
BESTAETIGT: Final = timedelta(minutes=10)


def moeglich(reg: Register, old: float, new: float, vergangen: timedelta) -> bool:
    """Liegt ein Zähler so weit über dem alten Stand, wie es in der Zeit sein kann?"""
    hours = max(0.0, vergangen.total_seconds()) / 3600
    return old <= new <= old + MAX_KW * hours + SPIEL_KWH


@dataclass
class _Stand:
    wert: float
    zeit: datetime


class Zaehlerschutz:
    """Lässt nur glaubwürdige Zählerstände durch und merkt sich den letzten, auch über Ausfälle.

    Zähler steigen nur. Ein Lesefehler (0, ein Sprung nach unten oder ein Unsinnswert) würde
    in der Statistik als Rücksetzen gelten und danach den ganzen Stand noch einmal zählen.
    Die Tageszähler setzt der Wechselrichter um Mitternacht zurück; erlaubt ist das zwischen
    23 und 2 Uhr (die Uhr im Gerät geht etwas falsch) und an einem neuen Tag nach einer Lücke.
    Bleibt ein abgelehnter Stand 10 Minuten lang stimmig, gilt er (etwa nach einem Gerätetausch).
    """

    def __init__(self) -> None:
        self._gut: dict[str, _Stand] = {}
        self._neu: dict[str, tuple[datetime, _Stand]] = {}  # abgelehnt: seit wann, letzter Stand

    def speicherbar(self) -> dict[str, list[Any]]:
        """Gute Stände zum Merken über einen Neustart."""
        return {k: [s.wert, s.zeit.isoformat()] for k, s in self._gut.items()}

    def laden(self, daten: Mapping[str, Any]) -> None:
        """Gemerkte Stände, damit auch der erste Wert nach einem Neustart geprüft wird."""
        for key, eintrag in daten.items():
            try:
                self._gut[key] = _Stand(float(eintrag[0]), datetime.fromisoformat(eintrag[1]))
            except (IndexError, KeyError, TypeError, ValueError):
                continue

    def __call__(self, reg: Register, new: float | None, now: datetime) -> float | None:
        """Der Wert, der gelten soll: der neue, sonst der letzte gute (None ohne einen)."""
        if new is None or not reg.counter:
            return new
        gut = self._gut.get(reg.key)
        grenze = MAX_HEUTE_KWH if reg.daily else MAX_GESAMT_KWH
        if new <= grenze and (reg.daily or new > 0) and self._glaubwuerdig(reg, gut, new, now):
            self._gut[reg.key] = _Stand(new, now)
            self._neu.pop(reg.key, None)
            return new
        return gut.wert if gut else None

    def _glaubwuerdig(self, reg: Register, gut: _Stand | None, new: float, now: datetime) -> bool:
        if gut is None or moeglich(reg, gut.wert, new, now - gut.zeit):
            return True
        if (
            reg.daily
            and new < gut.wert
            and (now.hour in (23, 0, 1) or now.date() != gut.zeit.date())
        ):
            return True
        seit, letzter = self._neu.get(reg.key, (now, _Stand(new, now)))
        if not moeglich(reg, letzter.wert, new, now - letzter.zeit):
            seit = now
        self._neu[reg.key] = (seit, _Stand(new, now))
        return now - seit >= BESTAETIGT
