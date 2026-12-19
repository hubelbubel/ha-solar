"""Register des ZCS Azzurro HYD (Modbus, Holding-Register) – ohne HA.

Adressen, Faktoren und Typen stammen aus der Modbus-YAML des Nutzers, die an der
Anlage lief. ``legacy`` ist die unique_id des Sensors in dieser YAML, ``entity_id`` die
neue ID in Solar. Beim Umzug wandert der Verlauf von der alten auf die neue ID.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Final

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


def plausible(reg: Register, old: float | None, new: float | None, hour: int) -> bool:
    """Darf ein Zähler den neuen Wert annehmen?

    Zähler steigen nur. Ein Lesefehler (0 oder ein Sprung nach unten) würde in der
    Statistik als Rücksetzen gelten und danach den ganzen Stand noch einmal zählen.
    Die Tageszähler setzt der Wechselrichter um Mitternacht zurück; erlaubt ist das
    zwischen 23 und 2 Uhr, damit eine etwas falsch gehende Uhr im Gerät nicht stört.
    """
    if new is None or not reg.counter or old is None or new >= old:
        return True
    return reg.daily and hour in (23, 0, 1)
