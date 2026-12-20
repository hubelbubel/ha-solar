"""Bilanz der PV-Anlage: Zeiträume, Kennzahlen, Strompreise und Ersparnis – ohne HA.

Die Mengen (kWh) kommen als Änderung eines Gesamtzählers in einem Zeitraum, im Betrieb
aus der Langzeitstatistik von Home Assistant. So rechnet die Ersparnis auch rückwirkend
mit den Preisen, die zur jeweiligen Zeit galten.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import re
from typing import Any, Final

# Zeiträume der Zähler
HEUTE: Final = "heute"
MONAT: Final = "monat"
JAHR: Final = "jahr"
PERIODS: Final = (HEUTE, MONAT, JAHR)

# Mengen
ERZEUGUNG: Final = "erzeugung"
NETZBEZUG: Final = "netzbezug"
EINSPEISUNG: Final = "einspeisung"
EIGENVERBRAUCH: Final = "eigenverbrauch"
QUOTE: Final = "eigenverbrauchsquote"
AUTARKIE: Final = "autarkie"


def period_starts(now: datetime) -> dict[str, datetime]:
    """Beginn von heute, diesem Monat und diesem Jahr in der Zeitzone von ``now``."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return {HEUTE: day, MONAT: day.replace(day=1), JAHR: day.replace(month=1, day=1)}


def kennzahlen(
    erzeugung: float | None, bezug: float | None, einspeisung: float | None
) -> dict[str, float | None]:
    """Eigenverbrauch (kWh), Eigenverbrauchsquote und Autarkie (%) aus drei Mengen.

    Eigenverbrauch = Erzeugung − Einspeisung (was ins Haus oder in den Akku ging).
    Quote = Eigenverbrauch ÷ Erzeugung. Autarkie = Eigenverbrauch ÷ (Eigenverbrauch + Bezug).
    """
    out: dict[str, float | None] = {EIGENVERBRAUCH: None, QUOTE: None, AUTARKIE: None}
    if erzeugung is None or einspeisung is None:
        return out
    eigen = max(0.0, erzeugung - einspeisung)
    out[EIGENVERBRAUCH] = round(eigen, 3)
    if erzeugung > 0:
        out[QUOTE] = round(min(100.0, eigen / erzeugung * 100), 1)
    if bezug is not None and eigen + bezug > 0:
        out[AUTARKIE] = round(eigen / (eigen + bezug) * 100, 1)
    return out


@dataclass(frozen=True)
class Preis:
    """Strompreise ab einem Tag, in €/kWh."""

    ab: date
    bezug: float
    verguetung: float


_LINE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})\s+([\d,.]+)\s+([\d,.]+)$")


def parse_preise(text: str) -> list[Preis]:
    """Zeilen „TT.MM.JJJJ Bezugspreis Vergütung“ in Cent je kWh, sortiert nach Datum.

    Leere Zeilen und Zeilen mit # werden übersprungen. Fehler: ValueError mit Zeilennummer.
    """
    out: list[Preis] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip().replace(";", " ")
        if not line:
            continue
        match = _LINE.match(re.sub(r"\s+", " ", line))
        if not match:
            raise ValueError(number)
        day, month, year, bezug, verg = match.groups()
        try:
            ab = date(int(year), int(month), int(day))
            cents = (float(bezug.replace(",", ".")), float(verg.replace(",", ".")))
        except ValueError as err:
            raise ValueError(number) from err
        if not all(0 <= c <= 200 for c in cents):
            raise ValueError(number)
        out.append(Preis(ab, round(cents[0] / 100, 5), round(cents[1] / 100, 5)))
    out.sort(key=lambda p: p.ab)
    if len({p.ab for p in out}) != len(out):
        raise ValueError(0)
    return out


def segmente(
    preise: list[Preis], start: datetime | None, end: datetime
) -> list[tuple[datetime, datetime, Preis]]:
    """Teilt [start, end) an den Preiswechseln. Vor dem ersten Preis wird nichts gerechnet.

    ``start`` None heißt: ab dem ersten Preis. Die Zeitzone kommt von ``end``.
    """
    out: list[tuple[datetime, datetime, Preis]] = []
    tz = end.tzinfo
    for i, preis in enumerate(preise):
        p_start = datetime(preis.ab.year, preis.ab.month, preis.ab.day, tzinfo=tz)
        nxt = preise[i + 1].ab if i + 1 < len(preise) else None
        p_end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=tz) if nxt else end
        s = p_start if start is None else max(p_start, start)
        e = min(p_end, end)
        if s < e:
            out.append((s, e, preis))
    return out


type Change = Callable[[str, datetime, datetime], Awaitable[float | None]]


@dataclass
class Ersparnis:
    """Ersparnis in € für heute, dieses Jahr, gesamt und die letzten 365 Tage."""

    heute: float = 0.0
    jahr: float = 0.0
    gesamt: float = 0.0
    letzte_365: float = 0.0
    kosten: float = 0.0
    details: list[dict[str, float | str]] = field(default_factory=list)

    @property
    def amortisation(self) -> float | None:
        """Wie viel der Anschaffung schon herein ist, in %."""
        if self.kosten <= 0:
            return None
        return round(self.gesamt / self.kosten * 100, 1)

    @property
    def rest(self) -> float | None:
        if self.kosten <= 0:
            return None
        return round(max(0.0, self.kosten - self.gesamt), 2)

    def voraussichtlich(self, today: date) -> date | None:
        """Tag, an dem die Anlage bei der Ersparnis der letzten 365 Tage abbezahlt ist."""
        rest = self.rest
        if rest is None:
            return None
        if rest == 0:
            return today
        if self.letzte_365 <= 0:
            return None
        days = rest / self.letzte_365 * 365
        if days > 365 * 60:
            return None
        return today + timedelta(days=round(days))


async def ersparnis_im_zeitraum(
    preise: list[Preis],
    start: datetime | None,
    end: datetime,
    change: Change,
    *,
    erzeugung: str,
    einspeisung: list[str],
) -> tuple[float, list[dict[str, float | str]]]:
    """Ersparnis = Eigenverbrauch × Bezugspreis + Einspeisung × Vergütung, je Preisabschnitt.

    ``einspeisung`` ist eine Liste von Statistik-IDs in der Reihenfolge der Wahl: Fehlt für
    einen Abschnitt die Statistik der ersten (etwa weil der Netzzähler jünger ist), gilt
    die nächste.
    """
    total = 0.0
    details: list[dict[str, float | str]] = []
    for s, e, preis in segmente(preise, start, end):
        erz = await change(erzeugung, s, e)
        if erz is None:
            continue
        exp: float | None = None
        for stat in einspeisung:
            exp = await change(stat, s, e)
            if exp is not None:
                break
        exp = min(max(exp or 0.0, 0.0), max(erz, 0.0))
        eigen = max(0.0, erz - exp)
        euro = eigen * preis.bezug + exp * preis.verguetung
        total += euro
        details.append(
            {
                "ab": s.date().isoformat(),
                "bis": e.date().isoformat(),
                "erzeugung_kwh": round(erz, 1),
                "einspeisung_kwh": round(exp, 1),
                "eigenverbrauch_kwh": round(eigen, 1),
                "euro": round(euro, 2),
            }
        )
    return round(total, 2), details


class Monoton:
    """Hält Zähler innerhalb eines Zeitraums steigend.

    Die Statistik hängt einige Minuten hinterher; ein neu gerechneter Wert kann deshalb
    kurz unter dem zuletzt gezeigten liegen. In der Statistik von Home Assistant gälte das
    als Rücksetzen. Neuer Zeitraum (anderer Beginn) = neuer Anfang.
    """

    def __init__(self) -> None:
        self._last: dict[str, tuple[datetime, float]] = {}

    def __call__(self, key: str, start: datetime, value: float | None) -> float | None:
        if value is None:
            return None
        last = self._last.get(key)
        if last is not None and last[0] == start and value < last[1]:
            return last[1]
        self._last[key] = (start, value)
        return value


def anhaengen(
    alt: Sequence[Mapping[str, Any]], ziel: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Stundenwerte einer älteren Zählerstatistik vor die erste Stunde der neuen setzen.

    Zeilen wie aus der Statistik: ``start`` (Zeitstempel), ``sum``, ``state``. Übernommen
    wird nur, was vor der ersten Stunde von ``ziel`` liegt; die Summen werden so
    verschoben, dass die letzte alte Stunde bei der ersten Summe der neuen Reihe endet.
    Die Stunde des Wechsels zählt dabei nicht (der neue Zähler fängt dort mit 0 an).
    """
    if not ziel:
        return []
    t0 = ziel[0]["start"]
    s0 = ziel[0].get("sum") or 0.0
    davor = [r for r in alt if r["start"] < t0 and r.get("sum") is not None]
    if not davor:
        return []
    offset = s0 - davor[-1]["sum"]
    return [
        {"start": r["start"], "sum": round(r["sum"] + offset, 3), "state": r.get("state")}
        for r in davor
    ]


@dataclass(frozen=True)
class Ausreisser:
    """Eine Stunde, deren Summenzuwachs nicht stimmen kann."""

    start: float  # Zeitstempel der Stunde
    zuwachs: float  # gebuchter Zuwachs (kWh)
    korrigiert: float  # plausibler Zuwachs (kWh)

    @property
    def korrektur(self) -> float:
        """Anpassung der Summe ab dieser Stunde."""
        return round(self.korrigiert - self.zuwachs, 3)


def ausreisser(rows: Sequence[Mapping[str, Any]], max_pro_stunde: float) -> list[Ausreisser]:
    """Stunden eines Gesamtzählers mit unmöglichem Summenzuwachs finden.

    Kurze Lesefehler (Zählerstand 0 oder Unsinn) wertet Home Assistant als Zählerwechsel
    und bucht beim Zurückspringen den ganzen Zählerstand als Zuwachs. Unmöglich ist ein
    Zuwachs unter 0 oder über ``max_pro_stunde``. Solche Stunden bekommen den Zuwachs aus
    dem Zählerstand seit dem letzten glaubwürdigen Stand, wenn der passt, sonst 0.
    """
    out: list[Ausreisser] = []
    prev_sum: float | None = None
    stand: float | None = None  # letzter glaubwürdiger Zählerstand
    for row in rows:
        summe = row.get("sum")
        if summe is None:
            continue
        state = row.get("state")
        if prev_sum is None:
            prev_sum, stand = summe, state
            continue
        zuwachs = summe - prev_sum
        prev_sum = summe
        aus_stand = None
        if state is not None and stand is not None and 0 <= state - stand <= max_pro_stunde:
            aus_stand = state - stand
        if 0 <= zuwachs <= max_pro_stunde:
            if state is not None and (stand is None or state >= stand):
                stand = state
            continue
        korrigiert = aus_stand if aus_stand is not None else 0.0
        if aus_stand is not None:
            stand = state
        out.append(Ausreisser(row["start"], round(zuwachs, 3), round(korrigiert, 3)))
    return out


def monate(start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    """Kalendermonate von ``start`` bis ``end``; der erste und letzte angeschnitten."""
    out: list[tuple[datetime, datetime]] = []
    s = start
    while s < end:
        nxt = (s.replace(day=1) + timedelta(days=32)).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        out.append((s, min(nxt, end)))
        s = nxt
    return out


async def ersparnis_je_monat(
    preise: list[Preis],
    end: datetime,
    change: Change,
    *,
    erzeugung: str,
    einspeisung: list[str],
    bezug: str | None = None,
) -> list[dict[str, Any]]:
    """Ersparnis und Mengen je Monat seit dem ersten Preis; Monate ohne Statistik fehlen."""
    if not preise:
        return []
    erster = preise[0].ab
    start = datetime(erster.year, erster.month, erster.day, tzinfo=end.tzinfo)
    out: list[dict[str, Any]] = []
    for s, e in monate(start, end):
        euro, details = await ersparnis_im_zeitraum(
            preise, s, e, change, erzeugung=erzeugung, einspeisung=einspeisung
        )
        if not details:
            continue
        zeile: dict[str, Any] = {
            "monat": f"{s.year:04d}-{s.month:02d}",
            "euro": euro,
            "erzeugung_kwh": round(sum(float(d["erzeugung_kwh"]) for d in details), 1),
            "einspeisung_kwh": round(sum(float(d["einspeisung_kwh"]) for d in details), 1),
            "eigenverbrauch_kwh": round(sum(float(d["eigenverbrauch_kwh"]) for d in details), 1),
            "bezug_kwh": None,
        }
        if bezug:
            wert = await change(bezug, s, e)
            zeile["bezug_kwh"] = None if wert is None else round(max(wert, 0.0), 1)
        out.append(zeile)
    return out
