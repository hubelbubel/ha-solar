#!/usr/bin/env python3
"""Zeichen der Integration. Die Zeichnung in svg() für jede Integration neu gestalten.

Erzeugt docs/logo.svg, docs/logo-dark.svg und brand/icon.png, dark_icon.png (+@2x).
Aufruf: python dev/brand.py  (Playwright + Chrome/Chromium)
"""

from __future__ import annotations

from pathlib import Path
import shutil

from playwright.sync_api import sync_playwright

DOMAIN = "solar"
LIGHT = {"ink": "#2b2b2e", "accent": "#c9a24a", "cell": "#3a3d44"}
DARK = {"ink": "#e8e4da", "accent": "#d8b45e", "cell": "#5a5e68"}


def svg(c: dict[str, str], size: int = 256) -> str:
    """Sonne über einem schräg stehenden Modul mit Zellen."""
    rays = "".join(
        f'<line x1="{170 + 44 * dx:.1f}" y1="{70 + 44 * dy:.1f}" x2="{170 + 60 * dx:.1f}" y2="{70 + 60 * dy:.1f}"/>'
        for dx, dy in ((1, 0), (0.71, -0.71), (0, -1), (-0.71, -0.71), (-1, 0), (0.71, 0.71))
    )
    # Modul als Parallelogramm, 3 × 4 Zellen
    cells = []
    for r in range(3):
        for k in range(4):
            x0 = 40 + k * 40 + r * 14
            y0 = 140 + r * 30
            cells.append(
                f'<path d="M{x0 + 4} {y0 + 4}h32l{14 * 0.8:.1f} {30 * 0.8:.1f}h-32z" fill="{c["cell"]}"/>'
            )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="{size}" height="{size}">'
        f'<circle cx="170" cy="70" r="32" fill="{c["accent"]}"/>'
        f'<g stroke="{c["accent"]}" stroke-width="10" stroke-linecap="round">{rays}</g>'
        f'<path d="M36 136h168l46 96H82z" fill="none" stroke="{c["ink"]}" stroke-width="12" stroke-linejoin="round"/>'
        + "".join(cells)
        + f'<line x1="146" y1="232" x2="146" y2="248" stroke="{c["ink"]}" stroke-width="12" stroke-linecap="round"/>'
        "</svg>"
    )


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    out = root / "custom_components" / DOMAIN / "brand"
    out.mkdir(parents=True, exist_ok=True)
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs" / "logo.svg").write_text(svg(LIGHT) + "\n")
    (root / "docs" / "logo-dark.svg").write_text(svg(DARK) + "\n")
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome) if chrome else pw.chromium.launch()
        for name, palette in (("icon", LIGHT), ("dark_icon", DARK)):
            for px, suffix in ((256, ""), (512, "@2x")):
                page = browser.new_page(viewport={"width": px, "height": px})
                page.set_content(
                    f'<body style="margin:0;background:transparent">{svg(palette, px)}</body>'
                )
                page.screenshot(
                    path=str(out / f"{name}{suffix}.png"),
                    omit_background=True,
                    clip={"x": 0, "y": 0, "width": px, "height": px},
                )
                page.close()
        browser.close()
    print("ok")


if __name__ == "__main__":
    main()
