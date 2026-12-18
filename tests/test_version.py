"""Die Version steht an drei Stellen und hat einen Eintrag im CHANGELOG."""

from __future__ import annotations

import json
from pathlib import Path
import re

from custom_components.solar.const import DOMAIN, VERSION

ROOT = Path(__file__).parents[1]


def test_version_ueberall_gleich() -> None:
    manifest = json.loads((ROOT / f"custom_components/{DOMAIN}/manifest.json").read_text())
    assert manifest["version"] == VERSION
    assert f"Version {VERSION}" in (ROOT / "README.md").read_text()
    assert re.search(
        rf"^## {re.escape(VERSION)} – ", (ROOT / "CHANGELOG.md").read_text(), re.MULTILINE
    )


def test_uebersetzungen_aktuell() -> None:
    """strings.json muss aus dev/build_translations.py erzeugt sein."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("bt", ROOT / "dev/build_translations.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name, lang in (
        ("strings.json", 1),
        ("translations/en.json", 1),
        ("translations/de.json", 0),
    ):
        stored = json.loads((ROOT / f"custom_components/{DOMAIN}/{name}").read_text())
        assert stored == module.build(lang), f"{name}: python dev/build_translations.py ausführen"
