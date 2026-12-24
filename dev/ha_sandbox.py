#!/usr/bin/env python3
"""Startet ein echtes Home Assistant im Sandkasten, richtet die Integration ein und macht Screenshots.

Ablauf: Simulator starten (falls in dev/sandbox.json angegeben), frisches HA mit der
Integration aus diesem Repo starten, Onboarding per API, Einrichtungen per Config-Flow-API
(`flows`, jeweils optional erst warten, bis eine oder mehrere Entitäten da sind), Dashboard aus `dashboard`
speichern, dann mit Playwright angemeldet die Seiten aus dev/sandbox.json fotografieren.
Ein Bild kann vorher Knöpfe drücken (`press`: Liste von [Domain, Dienst, Daten]) und
Elemente anklicken (`click`: CSS-Selektoren, auch durch Shadow-DOM); `full_page` nimmt die
ganze Seite auf. Ein Eintrag in `flows` kann danach Optionen setzen (`options`: Eingaben des
Options-Flows), `calls` ruft vor den Bildern Dienste auf (`zeitpunkt_in_min` wird zu einer Zeit
ab jetzt), `configuration` ergänzt die configuration.yaml, `scroll` rollt ein Element ins Bild, `tap` tippt auf Koordinaten.
`vor_dem_start` ist ein Befehl (Liste, `{conf}` wird zum Konfigurationsordner), der vor dem Start
von HA läuft, etwa um `.storage` zu füllen. `ws_befehle` ist ein Befehl, dessen Ausgabe eine
JSON-Liste von Websocket-Anfragen ist; sie gehen nach den Einrichtungen an HA (etwa
`recorder/import_statistics`). `yaml` ergänzt Zeilen in der configuration.yaml, `attrappen` nennt
Ordner unter dev/, die als fremde Integrationen geladen werden, `pruefen` ist ein Ausdruck im
Browser, dessen Ergebnis ins Protokoll kommt.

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

# Vorinstalliertes Chromium der Cloud-Sitzungen (passt zur dortigen Playwright-Version)
CLOUD_CHROME = "/opt/pw-browsers/chromium" if Path("/opt/pw-browsers/chromium").exists() else None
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
        try:
            result = http(
                "POST", f"/api/config/config_entries/flow/{result['flow_id']}", step, token
            )
        except urllib.error.HTTPError as err:
            raise SystemExit(
                f"Einrichtung {domain}: {err.code} {err.read().decode()[:500]}\nFormular: {result}"
            ) from err
    if result.get("type") != "create_entry":
        raise SystemExit(f"Einrichtung nicht abgeschlossen: {result}")
    return result


def run_options(entry_id: str, data: dict[str, Any], token: str) -> None:
    """Setzt die Optionen eines Eintrags über den Options-Flow."""
    result = http("POST", "/api/config/config_entries/options/flow", {"handler": entry_id}, token)
    result = http(
        "POST", f"/api/config/config_entries/options/flow/{result['flow_id']}", data, token
    )
    if result.get("type") != "create_entry":
        raise SystemExit(f"Optionen nicht gesetzt: {result}")


def call(domain: str, service: str, data: dict[str, Any], token: str) -> None:
    data = dict(data)
    if (minuten := data.pop("zeitpunkt_in_min", None)) is not None:
        zeit = time.gmtime(time.time() + float(minuten) * 60)
        data["zeitpunkt"] = time.strftime("%Y-%m-%dT%H:%M:00+00:00", zeit)
    http("POST", f"/api/services/{domain}/{service}", data, token)


def wait_entity(entity_id: str, token: str, timeout: float = 120) -> None:
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            http("GET", f"/api/states/{entity_id}", token=token)
            return
        except urllib.error.HTTPError:
            time.sleep(2)
    raise SystemExit(f"{entity_id} ist nicht erschienen")


def ws_requests(requests: list[dict[str, Any]], token: str, what: str) -> None:
    """Schickt Websocket-Anfragen nacheinander; bricht ab, wenn eine scheitert."""
    import asyncio

    import aiohttp

    async def run() -> None:
        async with (
            aiohttp.ClientSession() as session,
            session.ws_connect(BASE.replace("http", "ws") + "/api/websocket", max_msg_size=0) as ws,
        ):
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            if (await ws.receive_json()).get("type") != "auth_ok":
                raise SystemExit("WebSocket-Anmeldung fehlgeschlagen")
            for number, request in enumerate(requests, start=1):
                await ws.send_json({"id": number, **request})
                answer = await ws.receive_json()
                if not answer.get("success"):
                    raise SystemExit(f"{what}: {answer}")

    asyncio.run(run())


def save_dashboard(config: dict[str, Any], token: str) -> None:
    """Legt ein Dashboard (`url_path`, Standard „sandkasten“) an und speichert seine Konfiguration."""
    url_path = config.get("url_path", "sandkasten")
    requests = [
        {
            "type": "lovelace/dashboards/create",
            "url_path": url_path,
            "title": config.get("title", "Sandkasten"),
            "mode": "storage",
            "show_in_sidebar": True,
        },
        {
            "type": "lovelace/config/save",
            "url_path": url_path,
            "config": {k: v for k, v in config.items() if k != "url_path"},
        },
    ]
    ws_requests(requests, token, "Dashboard nicht gespeichert")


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
    chrome = shutil.which("google-chrome") or shutil.which("chromium") or CLOUD_CHROME
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome) if chrome else pw.chromium.launch()
        for shot in cfg["shots"]:
            width, height = shot.get("size", [390, 844])
            context = browser.new_context(
                viewport={"width": width, "height": height},
                device_scale_factor=2,
                locale="de-DE",
                timezone_id="Europe/Berlin",
            )
            context.add_init_script(f"localStorage.setItem('hassTokens', {json.dumps(stored)});")
            if shot.get("dark"):
                context.add_init_script(
                    "localStorage.setItem('selectedTheme', JSON.stringify({dark: true}));"
                )
            page = context.new_page()
            page.on("pageerror", lambda e, n=shot["name"]: errors.append(f"{n}: {e}"))
            for domain, service, data in shot.get("press", []):
                http("POST", f"/api/services/{domain}/{service}", data, tokens["access_token"])
            page.goto(BASE + shot["path"])
            page.wait_for_timeout(shot.get("wait_ms", 6000))
            for selector in shot.get("click", []):
                page.locator(selector).first.click()
                page.wait_for_timeout(800)
            for x, y in shot.get("tap", []):
                page.mouse.click(x, y)
                page.wait_for_timeout(1500)
            if target := shot.get("scroll"):
                page.locator(target).first.scroll_into_view_if_needed()
                page.wait_for_timeout(500)
            page.screenshot(
                path=str(out / f"{shot['name']}.png"), full_page=shot.get("full_page", False)
            )
            if probe := shot.get("pruefen"):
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
    parser.add_argument("--nur", help="nur Aufnahmen, deren Name so beginnt (mit Komma getrennt)")
    args = parser.parse_args()
    cfg = json.loads((ROOT / "dev" / "sandbox.json").read_text())
    if args.nur:
        cfg["shots"] = [s for s in cfg["shots"] if s["name"].startswith(tuple(args.nur.split(",")))]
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
        + cfg.get("configuration", "")
    )
    # weitere Konfiguration aus sandbox.json, etwa Template-Sensoren als Ersatz für Geräte
    if extra := cfg.get("yaml"):
        with (conf / "configuration.yaml").open("a") as f:
            f.write("\n".join(extra) + "\n")
    # Attrappen fremder Integrationen (Ordner unter dev/). Ihr Manifest heißt im Repo attrappe.json,
    # weil hassfest in der CI jede manifest.json prüft.
    for name in cfg.get("attrappen", []):
        ziel = conf / "custom_components" / name
        shutil.copytree(ROOT / "dev" / name, ziel, ignore=shutil.ignore_patterns("__pycache__"))
        (ziel / "attrappe.json").rename(ziel / "manifest.json")

    if before := cfg.get("vor_dem_start"):
        subprocess.run(
            [sys.executable, *(arg.replace("{conf}", str(conf)) for arg in before)],
            cwd=ROOT,
            check=True,
        )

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
                # nicht im Repo starten: Dort gewönne dessen custom_components, Attrappen fehlten
                cwd=conf,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
        )
        wait_for_ha(log)
        tokens = onboard()
        wait_running(tokens["access_token"])
        flows = cfg.get("flows") or [{"domain": domain, "steps": cfg["flow"]}]
        for flow in flows:
            wait = flow.get("wait_for") or []
            for entity_id in [wait] if isinstance(wait, str) else wait:
                wait_entity(entity_id, tokens["access_token"])
            entry = run_flow(flow["domain"], flow["steps"], tokens["access_token"])
            print(f"Eingerichtet: {entry['title']}")
            if options := flow.get("options"):
                run_options(entry["result"]["entry_id"], options, tokens["access_token"])
        if dashboard := cfg.get("dashboard"):
            save_dashboard(dashboard, tokens["access_token"])
        if command := cfg.get("ws_befehle"):
            output = subprocess.run(
                [sys.executable, *command], cwd=ROOT, check=True, capture_output=True, text=True
            ).stdout
            ws_requests(json.loads(output), tokens["access_token"], "Websocket-Befehl gescheitert")
        for domain_, service, data in cfg.get("calls", []):
            call(domain_, service, data, tokens["access_token"])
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
