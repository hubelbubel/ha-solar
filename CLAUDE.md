# CLAUDE.md

Home-Assistant-Integration „Solar“ (Domain `solar`, per HACS installierbar): PV-Panel für Wechselrichter und Tigo-Optimierer, entstanden aus der Vorlage `hubelbubel/ha-integration-vorlage` und dem PV-Bereich des Energy Hub (bis 0.9). Beschreibung für Nutzer: `README.md`.

## Aufbau

- `geraet/anlage.py`: Status-Codes des Wechselrichters, Bewertung der Optimierer (gemeldet, schwach, ausgefallen) – ohne HA.
- `geraet/tigo.py`: Optimierer und Strings aus dem Entitätsregister von tigo_rs485 – ohne HA (Abschrift aus dem Energy Hub).
- `coordinator.py`: liest alle 30 s, speichert die Anordnung der Kacheln (`Store` `solar.daten`), übernimmt beim ersten Start `pv_grid` aus `.storage/energy_hub.state`.
- `config_flow.py`: Vorbelegung aus den Optionen des Energy Hub, sonst `SUGGESTIONS` (Namen der Azzurro-YAML des Nutzers).
- `websocket_api.py`: `solar/config`, `solar/layout`, `solar/set_grid`.
- `frontend/solar-panel.js`: Panel ohne Build, Design „Anthrazit & Gold“ (Tokens `--ds-*` wie `ha-mova-vacuum-card/frontend/src/design.ts`, gemeinsam ändern). Rechenfunktionen als `export function`, getestet in `tests/panel.test.mjs`. Schwellen in `PV_LIMITS`. Reiter per `?tab=`.
- Zweite Dachfläche (Optionen, beim Nutzer A1–A3 auf der Nordgaube): verglichen wird je String und Fläche, in `lage` (Python) und über `pvFlaechen`/`pvMediane` (Panel). Neue Vergleiche mit einem Median immer darüber.
- Ruhe beim Scrollen: `_queueRender` wartet, solange gescrollt wird, und `_betrifftSolar` überspringt fremde Änderungen. Text mit wechselnder Länge über den Kacheln nur über `_schreibeLage`; keine `backdrop-filter` auf dem Hausbild (flackert auf iOS).
- Hausbild: `hausbild.py` wählt die Live-Sensoren (Optionen, sonst Energy Hub, sonst `HAUS_VORSCHLAG`), Rechnung in `hausWerte`, Aufbau in `_buildHaus`/`_renderHaus`. `haus-tag.webp` und `haus-nacht.webp` sind deckungsgleich aus einem Blender-Modell gerechnet; bei einem neuen Bild `HAUS_ZIELE` anpassen. Das Foto des Hauses nie committen (öffentliches Repo).
- `frontend/solar-karten.js`: Karten für Dashboards, auf jeder Seite geladen und deshalb klein; lädt `solar-panel.js` erst bei Bedarf und leitet die Ansicht von `SolarPanel` ab. Wer dort `_pv…`-Methoden umbenennt, zieht die Karte nach (`tests/karten.test.mjs`).
- Sandkasten: `dev/tigo_rs485/` ist eine Attrappe mit 16 Optimierern, `dev/statistik.py` spielt Anordnung und 6 Tage Statistik ein.
- Solar spricht selbst kein Modbus; der Azzurro kommt über die Modbus-YAML des Nutzers (TCP 192.168.20.20:502, slave 1).

## Wer und wie

- Der Nutzer arbeitet vom Handy aus. Claude Code läuft in der Cloud und erreicht weder sein Home Assistant noch seine Geräte.
- Rückmeldungen von der echten Anlage kommen als Diagnose-Datei oder Screenshot im Chat. Daraus werden Testdaten.
- Neue Funktionen zum Ausprobieren erst als Beta-Version (`0.2.0b1`), stabile Version nach seiner Rückmeldung.
- Keine Pull Requests: Änderungen direkt auf `main`. Gepusht wird erst nach ausdrücklichem „pushen“.
- Zu jeder Änderung an Oberflächen (Panel, Einrichtung, Entitäten) Screenshots schicken: Handy 390×844, Tablet 820×1180, aus `dev/ha_sandbox.py` (echtes HA) und, falls es ein Panel gibt, aus der Vorschau.

## Sprache und Stil

- Alles deutsch: Texte, README, Kommentare, Docstrings, Testnamen, Commit-Messages. Bezeichner im Code und Zustandsschlüssel der Entitäten englisch oder deutsch ohne Umlaute, immer klein mit Unterstrich.
- README sachlich, Schwellen und Bereiche als Tabellen mit echten Zahlen. Ganz oben der Hinweis „Nutzung auf eigene Gefahr“.

## Regeln für Home Assistant

- Einrichtung nur über die Oberfläche (`config_flow`), mit Prüfung vor dem Anlegen und Neu-Konfigurieren (`reconfigure`). Keine YAML-Konfiguration.
- Gerätelogik in einer eigenen Bibliothek ohne HA-Importe (`geraet/`); für Core müsste sie auf PyPI.
- `DataUpdateCoordinator`, `entry.runtime_data`, `has_entity_name`, Namen über `translation_key`, auch der Gerätename. Unique ID aus einer Seriennummer, wenn das Gerät eine liefert.
- Fehler als `UpdateFailed` bzw. `HomeAssistantError` mit `translation_key`. Zähler mit `TOTAL_INCREASING` behalten ihren Wert bei Ausfall (`RestoreSensor`).
- Selten Gebrauchtes `entity_registry_enabled_default=False`, Technisches `EntityCategory.DIAGNOSTIC`, Einstellungen `EntityCategory.CONFIG`, `PARALLEL_UPDATES` je Plattform.
- Diagnose mit geschwärzten Zugangsdaten. `quality_scale.yaml` ehrlich halten.
- Teilt sich das Gerät eine Verbindung mit anderen (Modbus), die gemeinsame Verbindung von HA nutzen (`homeassistant.components.modbus.async_get_unit`).

## Feste Abläufe

- **Texte** nur in `dev/build_translations.py`, dann `python dev/build_translations.py` und alle JSON committen. Ein Test prüft das.
- **Testbibliotheken:** CI und `dev/setup.sh` installieren die `.lock`-Datei. Änderungen nur in der `.txt`, dann `bash dev/sperren.sh` und beide committen; das setzt auch die Version von hassfest in der CI.
- **Gemeinsamer Test:** Die CI startet alle eigenen Integrationen zusammen (`ha-zuhause/tests_gemeinsam`), vor dem Release. Lokal: `cd ../ha-zuhause && pytest tests_gemeinsam -q -n auto`. Schlüssel, Attribute und Zustände, die andere Integrationen lesen, nicht einfach umbenennen.
- **Diagnose:** `diagnose.py` ist der gemeinsame Teil aller Integrationen (Abschrift aus `ha-integration-vorlage`, dort getestet, gemeinsam ändern), `diagnostics.py` ergänzt die eigenen Teile. Der Nutzer schickt nur diese Datei: Neue Zustände und Quellen dort aufnehmen. Teile als `lambda`, weil sie erst bei geladenem Eintrag gerechnet werden.
- **Icon:** Motiv in `dev/brand.py`, dann `python dev/brand.py` und `brand/` committen.
- **Version** in `const.py`, `manifest.json` und README „Stand“, dazu „## x.y.z – TT.MM.JJJJ“ in `CHANGELOG.md` mit Punkten für Nutzer (deutsch, ohne Interna). Die CI legt daraus das Release an.
- **Sandkasten:** `dev/sandbox.json` beschreibt Simulator (falls nötig), Eingaben im Config-Flow und die Seiten für Screenshots.

## Prüfen (vor jedem Commit)

```bash
pytest tests -q && node --test tests/*.mjs
ruff check custom_components tests dev && ruff format --check custom_components && mypy
python dev/ha_sandbox.py /tmp/ha-shots
```

Grüne Tests heißen nicht „funktioniert an der Anlage“. Sag dem Nutzer, was er an der echten Anlage prüfen soll.
