"""Rechenkern ohne HA: Register, Zählerschutz, Preise, Kennzahlen, Ersparnis."""

from __future__ import annotations

from datetime import UTC, date, datetime
import json
from zoneinfo import ZoneInfo

import pytest

from custom_components.solar.geraet import bilanz as b
from custom_components.solar.geraet.azzurro import REGISTERS_BY_KEY, Zaehlerschutz, decode


def test_dekodieren_mit_faktoren_und_uint32() -> None:
    raw = {1028: 2, 1156: 5001, 1412: 6124, 1413: 510, 1414: 312, 1417: 5}
    raw.update({1670: 2, 1671: 11031})
    werte = decode(raw)
    assert werte["pv1_leistung"] == 3120
    assert werte["pv1_spannung"] == 612.4
    assert werte["pv1_strom"] == 5.1
    assert werte["netz_frequenz"] == 50.01
    assert werte["erzeugung_gesamt"] == 14210.3
    assert werte["pv_leistung"] == 3170
    assert werte["erzeugung_heute"] is None  # nicht gelesen


def _um(hour: int, minute: int = 0, tag: int = 19) -> datetime:
    return datetime(2026, 12, tag, hour, minute, tzinfo=ZoneInfo("Europe/Berlin"))


def test_zaehlerschutz_verwirft_null_und_ruecksprung() -> None:
    schutz = Zaehlerschutz()
    gesamt = REGISTERS_BY_KEY["erzeugung_gesamt"]
    heute = REGISTERS_BY_KEY["erzeugung_heute"]
    assert schutz(gesamt, 14210.3, _um(12)) == 14210.3
    assert schutz(gesamt, 0, _um(12, 1)) == 14210.3
    assert schutz(gesamt, None, _um(12, 2)) is None  # Ausfall
    assert schutz(gesamt, 0, _um(12, 3)) == 14210.3  # gilt auch danach noch
    assert schutz(gesamt, 14210.4, _um(12, 4)) == 14210.4
    assert schutz(heute, 8.4, _um(12)) == 8.4
    assert schutz(heute, 0, _um(12, 1)) == 8.4
    assert schutz(heute, 0, _um(23)) == 0
    assert schutz(REGISTERS_BY_KEY["pv1_leistung"], 0, _um(12)) == 0


def test_zaehlerschutz_gilt_auch_nach_einem_neustart() -> None:
    gesamt = REGISTERS_BY_KEY["erzeugung_gesamt"]
    vorher = Zaehlerschutz()
    vorher(gesamt, 14210.3, _um(12))
    schutz = Zaehlerschutz()
    schutz.laden({**json.loads(json.dumps(vorher.speicherbar())), "kaputt": ["x"], "leer": None})
    assert schutz(gesamt, 90_000.0, _um(12, 2)) == 14210.3
    assert schutz(gesamt, 14210.4, _um(12, 3)) == 14210.4


def test_zaehlerschutz_gesamt_faengt_nie_mit_null_an() -> None:
    schutz = Zaehlerschutz()
    gesamt = REGISTERS_BY_KEY["erzeugung_gesamt"]
    assert schutz(gesamt, 0, _um(12)) is None
    assert schutz(gesamt, 14210.3, _um(12, 1)) == 14210.3


def test_zaehlerschutz_unsinnswert_sperrt_die_richtigen_werte_nicht() -> None:
    schutz = Zaehlerschutz()
    gesamt = REGISTERS_BY_KEY["erzeugung_gesamt"]
    assert schutz(gesamt, 14210.3, _um(12)) == 14210.3
    assert schutz(gesamt, 296_000_000.0, _um(12, 1)) == 14210.3
    assert schutz(gesamt, 90_000.0, _um(12, 2)) == 14210.3
    assert schutz(gesamt, 14210.5, _um(12, 3)) == 14210.5


def test_zaehlerschutz_nach_langer_luecke_und_geraetetausch() -> None:
    schutz = Zaehlerschutz()
    gesamt = REGISTERS_BY_KEY["erzeugung_gesamt"]
    heute = REGISTERS_BY_KEY["erzeugung_heute"]
    schutz(gesamt, 14210.3, _um(12))
    schutz(heute, 8.4, _um(12))
    # HA hing über Nacht: 20 kWh mehr, Tageszähler wieder klein
    assert schutz(gesamt, 14230.3, _um(10, tag=20)) == 14230.3
    assert schutz(heute, 1.2, _um(10, tag=20)) == 1.2
    # neues Gerät: der kleine Stand gilt erst, wenn er 10 Minuten stimmig bleibt
    assert schutz(gesamt, 3.0, _um(11, 0, 20)) == 14230.3
    assert schutz(gesamt, 3.1, _um(11, 5, 20)) == 14230.3
    assert schutz(gesamt, 3.2, _um(11, 10, 20)) == 3.2


def test_preise_lesen() -> None:
    preise = b.parse_preise("01.01.2025 29 7,9\n# Kommentar\n\n1.5.2023 32,5 8.2")
    assert preise == [
        b.Preis(date(2023, 5, 1), 0.325, 0.082),
        b.Preis(date(2025, 1, 1), 0.29, 0.079),
    ]
    with pytest.raises(ValueError, match="2"):
        b.parse_preise("01.05.2023 32 8\n31.02.2024 30 8")
    with pytest.raises(ValueError):
        b.parse_preise("01.05.2023 32 8\n01.05.2023 30 8")


def test_abschnitte_an_preiswechseln() -> None:
    preise = b.parse_preise("01.05.2023 32 8\n01.01.2025 29 8")
    end = datetime(2025, 3, 1, tzinfo=UTC)
    seg = b.segmente(preise, datetime(2024, 12, 1, tzinfo=UTC), end)
    assert [(s.date(), e.date(), p.bezug) for s, e, p in seg] == [
        (date(2024, 12, 1), date(2025, 1, 1), 0.32),
        (date(2025, 1, 1), date(2025, 3, 1), 0.29),
    ]
    assert b.segmente(preise, None, end)[0][0].date() == date(2023, 5, 1)


def test_kennzahlen() -> None:
    k = b.kennzahlen(20.0, 2.0, 5.0)
    assert k == {
        "eigenverbrauch": 15.0,
        "eigenverbrauchsquote": 75.0,
        "autarkie": 88.2,
        "verbrauch": 17.0,
    }
    assert b.kennzahlen(20.0, None, 5.0)["verbrauch"] is None
    assert b.kennzahlen(0.0, 3.0, 0.0)["eigenverbrauchsquote"] is None
    assert b.kennzahlen(None, 3.0, 0.0)["eigenverbrauch"] is None


async def test_ersparnis_rueckwirkend_mit_ersatz_fuer_die_einspeisung() -> None:
    preise = b.parse_preise("01.01.2024 30 8\n01.01.2025 25 7")

    async def change(stat: str, s: datetime, e: datetime) -> float | None:
        if stat == "erz":
            return 1000.0
        if stat == "netz":  # Netzzähler erst ab 2025
            return 300.0 if s.year == 2025 else None
        return 400.0

    end = datetime(2026, 1, 1, tzinfo=UTC)
    euro, details = await b.ersparnis_im_zeitraum(
        preise, None, end, change, erzeugung="erz", einspeisung=["netz", "wr"]
    )
    assert details[0]["einspeisung_kwh"] == 400  # Wechselrichter als Ersatz
    assert details[1]["einspeisung_kwh"] == 300
    assert euro == pytest.approx(600 * 0.30 + 400 * 0.08 + 700 * 0.25 + 300 * 0.07)


def test_amortisation_und_prognose() -> None:
    e = b.Ersparnis(gesamt=4000, letzte_365=1000, kosten=10000)
    assert e.amortisation == 40
    assert e.rest == 6000
    assert e.voraussichtlich(date(2026, 1, 1)) == date(
        2031, 12, 31
    )  # 6 × 365 Tage, 2028 ist Schaltjahr
    assert b.Ersparnis(gesamt=1, kosten=0).amortisation is None


def test_monoton_innerhalb_eines_zeitraums() -> None:
    m = b.Monoton()
    t1, t2 = datetime(2026, 12, 1, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC)
    assert m("x", t1, 10.0) == 10.0
    assert m("x", t1, 9.5) == 10.0
    assert m("x", t1, 11.0) == 11.0
    assert m("x", t2, 0.2) == 0.2


def test_aeltere_statistik_anhaengen() -> None:
    alt = [{"start": h * 3600.0, "sum": h + 1.0, "state": 100 + h} for h in range(6)]
    ziel = [{"start": h * 3600.0, "sum": 0.5 + h - 6, "state": 10.0} for h in range(4, 9)]
    neu = b.anhaengen(alt, ziel)
    # nur die Stunden vor dem Anfang des Ziels (4 Uhr), letzte endet bei dessen erster Summe
    assert [r["start"] for r in neu] == [0.0, 3600.0, 7200.0, 10800.0]
    assert neu[-1]["sum"] == ziel[0]["sum"]
    assert neu[1]["sum"] - neu[0]["sum"] == 1.0
    assert neu[0]["state"] == 100
    assert b.anhaengen(alt, []) == []
    assert b.anhaengen([], ziel) == []


def test_ausreisser_nach_kurzem_lesefehler() -> None:
    # Zählerstand kurz 0, später einmal Unsinn; Summen so, wie Home Assistant sie bucht
    states = [1000.0, 1002.0, 0.0, 1004.0, 1006.0, 4e9, 1008.0, 1010.0]
    sums = [0.0, 2.0, 2.0, 1006.0, 1008.0, 1008.0 + 4e9 - 1006.0]
    sums += [sums[-1] + 1008.0, sums[-1] + 1010.0]
    rows = [
        {"start": 3600.0 * i, "state": s, "sum": u}
        for i, (s, u) in enumerate(zip(states, sums, strict=True))
    ]
    fehler = b.ausreisser(rows, 20)
    assert [(f.start, f.korrigiert) for f in fehler] == [
        (3 * 3600.0, 2.0),
        (5 * 3600.0, 0.0),
        (6 * 3600.0, 2.0),
    ]
    # nach der Korrektur genau der Zuwachs des Zählers: 1000 → 1010
    assert sums[-1] + sum(f.korrektur for f in fehler) == pytest.approx(10.0)


def test_ausreisser_keine_bei_normalem_verlauf() -> None:
    rows = [{"start": 3600.0 * i, "state": 50.0 + 3 * i, "sum": 3.0 * i} for i in range(48)]
    assert b.ausreisser(rows, 20) == []


def test_wallbox_solaranteil_je_stunde() -> None:
    preise = [b.Preis(date(2026, 1, 1), 0.30, 0.08)]
    t = datetime(2026, 6, 1, 12, tzinfo=UTC).timestamp()
    stunden = {
        # Mittag: Haus 2 + Wallbox 11 kWh, Bezug 3 → 10/13 aus der Anlage
        t: {"erzeugung": 10.0, "einspeisung": 0.0, "bezug": 3.0, "wallbox": 11.0},
        # Nacht: alles aus dem Netz
        t + 12 * 3600: {"erzeugung": 0.0, "einspeisung": 0.0, "bezug": 11.0, "wallbox": 11.0},
        # Akku deckt die Ladung
        t + 13 * 3600: {
            "erzeugung": 0.0,
            "einspeisung": 0.0,
            "bezug": 0.0,
            "entladen": 5.0,
            "wallbox": 4.5,
        },
    }
    kwh, euro = b.wallbox_solar(stunden, preise, UTC)["2026-06"]
    solar = 11 * 10 / 13 + 4.5
    assert kwh == pytest.approx(solar, abs=0.05)
    assert euro == pytest.approx(solar * 0.30, abs=0.02)


async def test_monate_mit_akku_und_kosten_ohne_pv() -> None:
    preise = [b.Preis(date(2026, 1, 1), 0.30, 0.08)]
    werte = {"erz": 300.0, "exp": 100.0, "bez": 150.0, "laden": 50.0, "entladen": 45.0}

    async def change(sid: str, start: datetime, end: datetime) -> float | None:
        return werte.get(sid)

    end = datetime(2026, 2, 1, tzinfo=UTC)
    [jan] = await b.ersparnis_je_monat(
        preise, end, change, erzeugung="erz", einspeisung=["exp"],
        zusatz=b.Zusatz(bezug="bez", akku_laden="laden", akku_entladen="entladen"),
    )  # fmt: skip
    assert jan["eigenverbrauch_kwh"] == 200
    assert jan["verbrauch_kwh"] == 200 + 150 - 50 + 45
    assert jan["ohne_pv_euro"] == pytest.approx(345 * 0.30)
    assert jan["mit_pv_euro"] == pytest.approx(150 * 0.30 - 100 * 0.08)
    assert jan["akku_euro"] == pytest.approx(45 * 0.30 - 50 * 0.08)
    assert jan["wallbox_kwh"] is None


def test_anhaengen_nur_ab_einem_tag() -> None:
    alt = [{"start": 3600.0 * i, "sum": float(i), "state": 100.0 + i} for i in range(10)]
    ziel = [{"start": 3600.0 * 10, "sum": 50.0, "state": 0.0}]
    neu = b.anhaengen(alt, ziel, ab=3600.0 * 6)
    assert [r["start"] for r in neu] == [3600.0 * i for i in range(6, 10)]
    assert neu[-1]["sum"] == 50.0
