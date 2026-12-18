#!/usr/bin/env python3
"""Macht aus der Vorlage eine neue Integration.

Aufruf (im Hauptordner des neuen Repos, einmal):
    python dev/neu.py <domain> "<Anzeigename>" <repo-name>
Beispiel:
    python dev/neu.py go_e_wallbox "go-e Wallbox" ha-go-e-wallbox

Ersetzt Domain, Namen, Klassenpräfix und Repo-Namen in allen Textdateien, benennt
custom_components/vorlage um und setzt CHANGELOG und Version auf 0.1.0 zurück.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
TEXT = {".py", ".json", ".yaml", ".yml", ".md", ".toml", ".txt", ".sh", ".js", ".mjs", ".html"}


def main() -> int:
    if len(sys.argv) != 4 or not re.fullmatch(r"[a-z][a-z0-9_]*", sys.argv[1]):
        print(__doc__)
        return 1
    domain, name, repo = sys.argv[1:]
    prefix = "".join(part.capitalize() for part in domain.split("_"))
    pairs = [
        (
            "Ist das hier noch die Vorlage selbst (Ordner `custom_components/vorlage`), dann gelten "
            "diese Regeln für die Vorlage; eine neue Integration entsteht mit "
            '`python dev/neu.py <domain> "<Name>" <repo>`.\n\n',
            "",
        ),
        ("ha-integration-vorlage", repo),
        ("VorlageConfigEntry", f"{prefix}ConfigEntry"),
        ("VorlageCoordinator", f"{prefix}Coordinator"),
        ("VorlageConfigFlow", f"{prefix}ConfigFlow"),
        ("VorlageEntity", f"{prefix}Entity"),
        ("VorlageSensorDescription", f"{prefix}SensorDescription"),
        ("VorlageSensor", f"{prefix}Sensor"),
        ('TITLE = "Vorlage"', f'TITLE = "{name}"'),
        ('"name": "Vorlage"', f'"name": "{name}"'),
        ("custom_components/vorlage", f"custom_components/{domain}"),
        ("custom_components.vorlage", f"custom_components.{domain}"),
        ('"vorlage"', f'"{domain}"'),
        ("integration/vorlage", f"integration/{domain}"),
        ("Domain `vorlage`", f"Domain `{domain}`"),
        ("# Vorlage für Home-Assistant-Integrationen", f"# {name}"),
    ]
    for path in ROOT.rglob("*"):
        if (
            path.is_dir()
            or SKIP & set(path.parts)
            or path.suffix not in TEXT
            or path.name == "neu.py"
        ):
            continue
        text = path.read_text()
        new = text
        for old, value in pairs:
            new = new.replace(old, value)
        if new != text:
            path.write_text(new)
    (ROOT / "custom_components" / "vorlage").rename(ROOT / "custom_components" / domain)
    print(
        f"Fertig: custom_components/{domain}. Als Nächstes: Gerätebibliothek, dev/build_translations.py,"
    )
    print("dev/brand.py (Motiv), README und CLAUDE.md anpassen; danach pytest, ruff, mypy.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
