"""Bewertung von Wechselrichter und Optimierern (geraet/anlage.py, ohne Home Assistant)."""

from __future__ import annotations

from custom_components.solar.geraet.anlage import Paneel, inverter_status, lage


def test_status_codes_von_zcs_azzurro() -> None:
    assert inverter_status("2").key == "am_netz"
    assert inverter_status("2.0").ok
    assert inverter_status("4").fault
    assert inverter_status("5").key == "fehler_dauerhaft"
    unbekannt = inverter_status("9")
    assert unbekannt.key is None
    assert unbekannt.text == "Code 9"
    assert inverter_status("Störung").fault
    assert inverter_status("unavailable") is None
    assert inverter_status(None) is None


def test_lage_je_string_gegen_den_median() -> None:
    out = lage(
        [
            Paneel("A1", "A", 240.0),
            Paneel("A2", "A", 250.0),
            Paneel("A3", "A", None),
            Paneel("A4", "A", 180.0),
            Paneel("B1", "B", 100.0),
            Paneel("B2", "B", 98.0),
        ]
    )
    assert out.total == 6
    assert out.reporting == 5
    assert out.lit
    assert out.off == ["A3"]
    assert out.weak == ["A4"]
    assert out.weakest == "A3"
    assert out.weakest_ratio == 0.0


def test_nachts_kein_ausfall() -> None:
    out = lage([Paneel("A1", "A", 0.0), Paneel("A2", "A", 3.0), Paneel("A3", "A", None)])
    assert not out.lit
    assert out.off == []
    assert out.weakest is None


def test_nordseite_wird_nur_mit_sich_verglichen() -> None:
    sued = [Paneel(f"A{i}", "A", 240.0) for i in range(1, 5)]
    ohne = lage([*sued, *(Paneel(f"A{i}", "A", 80.0) for i in (14, 15, 16))])
    assert ohne.weak == ["A14", "A15", "A16"]
    nord = [Paneel(label, "A", w, "Nordseite") for label, w in (("A14", 80.0), ("A15", 82.0))]
    out = lage([*sued, *nord, Paneel("A16", "A", 40.0, "Nordseite")])
    assert out.weak == ["A16"]
    assert out.off == []
    assert out.weakest == "A16"


def test_nordseite_im_schwachen_licht_kein_ausfall() -> None:
    """Die Südseite hat schon Licht, die Optimierer im Norden schlafen noch."""
    sued = [Paneel(f"A{i}", "A", 90.0) for i in range(1, 5)]
    out = lage([*sued, *(Paneel(f"A{i}", "A", 0.0, "Nordseite") for i in (14, 15, 16))])
    assert out.lit
    assert out.off == []
