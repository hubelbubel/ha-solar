#!/usr/bin/env python3
"""Startet ein echtes Home Assistant im Sandkasten, richtet die Integration ein und macht Screenshots.

Ablauf: Simulator starten (falls in dev/sandbox.json angegeben), frisches HA mit der
Integration aus diesem Repo starten, Onboarding per API, Einrichtung per Config-Flow-API,
dann mit Playwright angemeldet die Seiten aus dev/sandbox.json fotografieren.

Aufruf (im Hauptordner, in der .venv):  python dev/ha_sandbox.py /tmp/ha-shots
Mit --offen bleibt HA nach den Screenshots laufen (http://127.0.0.1:8123, claude / sandkasten).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8123"
CLIENT_ID = f"{BASE}/"
USER, PASSWORD = "claude", "sandkasten"


def http(
    method: str, path: str, data: Any = None, token: str | None = None, form: bool = False
) -> Any:
    body = None
    headers = {}
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = resp.read().decode()
        return json.loads(text) if text else None


def wait_for_ha(log: Path, timeout: float = 600) -> None:
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            http("GET", "/api/onboarding")
            return
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(2)
    print(log.read_text()[-4000:] if log.exists() else "kein Protokoll")
    raise SystemExit("Home Assistant ist nicht gestartet")


def onboard() -> dict[str, Any]:
    """Legt den Nutzer an und schließt das Onboarding ab; gibt die Tokens zurück."""
    code = http(
        "POST",
        "/api/onboarding/users",
        {
            "client_id": CLIENT_ID,
            "name": "Claude",
            "username": USER,
            "password": PASSWORD,
            "language": "de",
        },
    )["auth_code"]
    tokens = http(
        "POST",
        "/auth/token",
        {"grant_type": "authorization_code", "code": code, "client_id": CLIENT_ID},
        form=True,
    )
    token = tokens["access_token"]
    for step, data in (
        ("core_config", {}),
        ("analytics", {}),
        ("integration", {"client_id": CLIENT_ID, "redirect_uri": f"{BASE}/?auth_callback=1"}),
    ):
        try:
            http("POST", f"/api/onboarding/{step}", data, token)
        except urllib.error.HTTPError as err:
            print(f"Onboarding {step}: {err.code}")
    return tokens


def wait_running(token: str, timeout: float = 600) -> None:
    """Wartet, bis HA fertig gestartet ist (sonst zeigt das Frontend nur „Wird geladen“)."""
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        if http("GET", "/api/config", token=token).get("state") == "RUNNING":
            return
        time.sleep(3)
    raise SystemExit("Home Assistant ist nicht fertig gestartet")


def run_flow(domain: str, steps: list[dict[str, Any]], token: str) -> dict[str, Any]:
    """Führt den Config-Flow mit den Eingaben aus sandbox.json durch."""
    result = http("POST", "/api/config/config_entries/flow", {"handler": domain}, token)
    for step in steps:
        result = http("POST", f"/api/config/config_entries/flow/{result['flow_id']}", step, token)
    if result.get("type") != "create_entry":
        raise SystemExit(f"Einrichtung nicht abgeschlossen: {result}")
    return result


def screenshots(cfg: dict[str, Any], tokens: dict[str, Any], out: Path) -> list[str]:
    from playwright.sync_api import sync_playwright

    errors: list[str] = []
    stored = json.dumps(
        {
            "access_token": tokens["access_token"],
            "refresh_token": tokens["refresh_token"],
            "expires_in": tokens["expires_in"],
            "token_type": "Bearer",
            "hassUrl": BASE,
            "clientId": CLIENT_ID,
            "expires": int(time.time() * 1000) + tokens["expires_in"] * 1000,
        }
    )
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome) if chrome else pw.chromium.launch()
        for shot in cfg["shots"]:
            width, height = shot.get("size", [390, 844])
            context = browser.new_context(
                viewport={"width": width, "height": height}, device_scale_factor=2, locale="de-DE"
            )
            context.add_init_script(f"localStorage.setItem('hassTokens', {json.dumps(stored)});")
            if shot.get("dark"):
                context.add_init_script(
                    "localStorage.setItem('selectedTheme', JSON.stringify({dark: true}));"
                )
            page = context.new_page()
            page.on("pageerror", lambda e, n=shot["name"]: errors.append(f"{n}: {e}"))
            page.goto(BASE + shot["path"])
            page.wait_for_timeout(shot.get("wait_ms", 6000))
            page.screenshot(path=str(out / f"{shot['name']}.png"))
            if probe := shot.get("pruefen"):
                # Ausdruck im Browser auswerten, Ergebnis ins Protokoll (zur Fehlersuche)
                print(f"{shot['name']}: {page.evaluate(probe)}")
            context.close()
        browser.close()
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", nargs="?", default="/tmp/ha-shots")
    parser.add_argument(
        "--offen", action="store_true", help="HA nach den Screenshots laufen lassen"
    )
    args = parser.parse_args()
    cfg = json.loads((ROOT / "dev" / "sandbox.json").read_text())
    domain = cfg["domain"]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    conf = Path(f"/tmp/ha-sandbox-{domain}")
    shutil.rmtree(conf, ignore_errors=True)
    (conf / "custom_components").mkdir(parents=True)
    (conf / "custom_components" / domain).symlink_to(ROOT / "custom_components" / domain)
    (conf / "configuration.yaml").write_text(
        "homeassistant:\n  name: Sandkasten\n  latitude: 49.14\n  longitude: 9.22\n"
        "  elevation: 160\n  unit_system: metric\n  time_zone: Europe/Berlin\n"
        "  currency: EUR\n  country: DE\n  language: de\n"
        "frontend:\nconfig:\n"
        f"logger:\n  default: warning\n  logs:\n    custom_components.{domain}: debug\n"
    )
    # weitere Konfiguration aus sandbox.json, etwa Template-Sensoren als Ersatz für Geräte
    if extra := cfg.get("yaml"):
        with (conf / "configuration.yaml").open("a") as f:
            f.write("\n".join(extra) + "\n")

    procs: list[subprocess.Popen[bytes]] = []
    log = conf / "home-assistant.log"
    try:
        if sim := cfg.get("simulator"):
            procs.append(subprocess.Popen([sys.executable, *sim], cwd=ROOT))
            time.sleep(1)
        procs.append(
            subprocess.Popen(
                [sys.executable, "-m", "homeassistant", "-c", str(conf), "--log-file", str(log)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
        )
        wait_for_ha(log)
        tokens = onboard()
        wait_running(tokens["access_token"])
        entry = run_flow(domain, cfg["flow"], tokens["access_token"])
        print(f"Eingerichtet: {entry['title']}")
        time.sleep(cfg.get("settle_s", 5))
        errors = screenshots(cfg, tokens, out)
        problems = [
            line
            for line in log.read_text().splitlines()
            if domain in line and ("ERROR" in line or "Traceback" in line)
        ]
        for line in errors:
            print("Hinweis aus dem Browser:", line)
        for line in problems:
            print("FEHLER", line)
        print(f"{len(cfg['shots'])} Bilder in {out}, Protokoll: {log}")
        if args.offen:
            print(f"HA läuft weiter: {BASE} ({USER} / {PASSWORD}). Beenden mit Strg+C.")
            procs[-1].wait()
        return 1 if problems else 0
    finally:
        for proc in reversed(procs):
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())
