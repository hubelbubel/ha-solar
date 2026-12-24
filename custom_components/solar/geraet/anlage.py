"""Lage der PV-Anlage: Status des Wechselrichters, Optimierer, schwache Paneele.

Ohne Home-Assistant-Importe. Die Schwellen sind dieselben wie im Panel (`PV_LIMITS`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from statistics import median

# Codes von ZCS Azzurro und Sofar (Register 1028) als Zustandsschlüssel
STATUS_CODES: dict[int, str] = {
    0: "wartet",
    1: "prueft",
    2: "am_netz",
    3: "notstrom",
    4: "fehler_behebbar",
    5: "fehler_dauerhaft",
    6: "update",
    7: "selbstladung",
}
FAULT = {"fehler_behebbar", "fehler_dauerhaft"}
_FAULT_TEXT = re.compile(r"fehler|fault|error|störung", re.IGNORECASE)
_OK_TEXT = re.compile(r"netz|grid|normal", re.IGNORECASE)

# Ab diesem Median der Leistung einer Gruppe gilt „Licht“: erst dann werden Paneele verglichen
LIGHT_W = 50.0
# Optimierer gilt als ausgefallen bis zu dieser Leistung
DROPOUT_W = 1.0
# Paneel gilt als schwach unter diesem Anteil am Median seiner Gruppe
WEAK_RATIO = 0.8


@dataclass(frozen=True)
class Status:
    """Status des Wechselrichters: Schlüssel (oder None bei freiem Text), Text, Fehler, am Netz."""

    key: str | None
    text: str
    fault: bool
    ok: bool


def inverter_status(raw: str | None) -> Status | None:
    """Übersetzt Code oder Text des Wechselrichters; None ohne gültigen Wert."""
    if raw is None:
        return None
    text = str(raw).strip()
    if text in ("", "unknown", "unavailable", "None"):
        return None
    if re.fullmatch(r"\d+(\.0+)?", text):
        code = int(float(text))
        key = STATUS_CODES.get(code)
        if key is None:
            return Status(key=None, text=f"Code {code}", fault=False, ok=False)
        return Status(key=key, text=key, fault=key in FAULT, ok=key == "am_netz")
    return Status(
        key=None, text=text, fault=bool(_FAULT_TEXT.search(text)), ok=bool(_OK_TEXT.search(text))
    )


@dataclass(frozen=True)
class Paneel:
    """Aktuelle Leistung eines Optimierers."""

    label: str
    string: str | None
    power: float | None
    flaeche: str | None = None
    """Name der zweiten Dachfläche, None für die Hauptfläche."""


@dataclass
class Lage:
    """Was die Entitäten zeigen."""

    total: int = 0
    reporting: int = 0
    lit: bool = False
    weakest: str | None = None
    weakest_ratio: float | None = None
    off: list[str] = field(default_factory=list)
    weak: list[str] = field(default_factory=list)


def lage(paneele: list[Paneel]) -> Lage:
    """Optimierer gemeldet, schwächstes Paneel und Ausfälle, gegen den Median der Vergleichsgruppe.

    Verglichen wird je String und Dachfläche: Eine Nordseite liefert auch ohne Fehler weniger.
    """
    out = Lage(total=len(paneele))
    out.reporting = sum(1 for p in paneele if p.power is not None and p.power > DROPOUT_W)
    gruppen: dict[tuple[str | None, str | None], list[Paneel]] = {}
    for p in paneele:
        gruppen.setdefault((p.string, p.flaeche), []).append(p)
    best: tuple[float, str] | None = None
    for members in gruppen.values():
        values = [p.power for p in members if p.power is not None]
        if len(values) < 2:
            continue
        med = median(values)
        if med < LIGHT_W:
            continue
        out.lit = True
        for p in members:
            if p.power is None or p.power <= DROPOUT_W:
                out.off.append(p.label)
                ratio = 0.0
            else:
                ratio = p.power / med
                if ratio < WEAK_RATIO:
                    out.weak.append(p.label)
            if best is None or ratio < best[0]:
                best = (ratio, p.label)
    if best is not None:
        out.weakest_ratio, out.weakest = round(best[0], 3), best[1]
    return out
