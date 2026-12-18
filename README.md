# Solar

Panel „Solar“ für Home Assistant: was das Dach gerade liefert, jedes Tigo-Paneel als Kachel an seinem Platz auf dem Dach, Verlauf, Vergleich zwischen Wechselrichter und Optimierern, eine Auswertung der letzten 7 Tage und ein CSV-Export. Dazu drei Entitäten für Automationen und Benachrichtigungen. Solar ersetzt den Bereich „PV“ des Energy Hub, der sich ab 1.0 auf den PV-Überschuss konzentriert.

> [!WARNING]
> **Nutzung auf eigene Gefahr.** Privates, inoffizielles Projekt. Für Probleme, Fehlfunktionen oder Schäden an Geräten, Anlagen, Gebäuden oder anderen Dingen, die durch die Nutzung entstehen, wird keine Haftung und keine Verantwortung übernommen. Es gilt die MIT-Lizenz ohne jede Gewährleistung (siehe `LICENSE`).

## Was Solar braucht

Solar spricht selbst kein Modbus und keinen Tigo-Bus. Es liest Entitäten, die schon in Home Assistant sind:

| Quelle | Wofür | Nötig |
|---|---|---|
| Sensoren des Wechselrichters (etwa ZCS Azzurro über eine Modbus-Konfiguration) | Leistung, MPPT, Status, Tageszähler | einer davon oder Tigo |
| Integration `tigo_rs485` | Leistung, Spannung, Strom, Temperatur je Optimierer | einer davon oder Wechselrichter |
| Recorder (Standard in HA) | Verlauf, Zeitleiste, Auswertung, Export | ja |

## Einrichtung

Einstellungen → Geräte & Dienste → Integration hinzufügen → „Solar“. Es gibt nur einen Eintrag.

- Ist der Energy Hub eingerichtet, übernimmt das Formular seine Auswahl für Wechselrichter und Strings.
- Sonst schlägt es die Namen aus der Modbus-Konfiguration unten vor, soweit es die Entitäten gibt.
- Ohne Wechselrichter-Sensor und ohne tigo_rs485 lässt sich nichts anlegen.
- Ändern: Eintrag → drei Punkte → „Neu konfigurieren“.
- Die Anordnung der Kacheln übernimmt Solar beim ersten Start aus dem Energy Hub.

| Feld | Beispiel (Azzurro-YAML) | Register |
|---|---|---|
| PV-Leistung | `sensor.pv_power` | 1414 |
| Status | `sensor.azzurro_status` | 1028 |
| MPPT 1 Leistung / Spannung / Strom | `sensor.pv_power`, `sensor.azzurro_pv1_spannung`, `sensor.azzurro_pv1_strom` | 1414, 1412, 1413 |
| MPPT 2 Leistung / Spannung / Strom | `sensor.azzurro_pv2_leistung`, `…_pv2_spannung`, `…_pv2_strom` | 1417, 1415, 1416 |
| Netzfrequenz | `sensor.azzurro_netz_frequenz` | 1156 |
| Erzeugung heute / gesamt | `sensor.pv_generation_today`, `sensor.pv_generation_total` | 1668, 1670 |
| Hausverbrauch heute / gesamt | `sensor.azzurro_hausverbrauch_heute`, `…_gesamt` | 1672, 1674 |
| Netzbezug heute / gesamt | `sensor.azzurro_netzbezug_heute`, `…_gesamt` | 1676, 1678 |
| Einspeisung heute / gesamt | `sensor.azzurro_netzeinspeisung_heute`, `…_gesamt` | 1680, 1682 |
| Tigo-String an MPPT 1 / 2 | `A` | – |

Register 1414 ist die Leistung von PV1. Hängen alle Module an MPPT 1, ist das die ganze Anlage; sonst fehlt PV2 in „PV-Leistung“. Ohne Feld „PV-Leistung“ rechnet Solar die Summe der MPPT.

## Panel

Reiter in der schwebenden Leiste unten. Oben im Kopf steht der gezeigte Tag; Tageswerte und Verläufe folgen ihm, Live-Werte bleiben live. Direkt öffnen: `/solar?tab=history` (auch `jetzt`, `verlauf`, `vergleich`, `auswertung`).

| Reiter | Inhalt |
|---|---|
| Jetzt | Satz zur Lage, Kacheln je Optimierer (W, V oder A), „Anordnen“ wie auf dem Dach, Zeitleiste über den Tag zum Wischen, Kennwerte |
| Verlauf | Anlage (Wechselrichter gegen Summe der Optimierer, Spannung, Strom) oder einzelne Paneele, 24 h, 48 h, 7 Tage |
| Vergleich | Wechselrichter und Optimierer je String, Ertrag je Paneel gegen den Median |
| Auswertung | Befunde der letzten 7 Tage, CSV-Export (4 Tabellen) |

Schwellen der Auswertung (`PV_LIMITS` im Panel, Setzungen dieses Projekts):

| Befund | Bedingung |
|---|---|
| Tag zählt | mittleres Paneel ≥ 0,15 kWh |
| dauerhaft schwächer | unter 90 % des Medians im String an ≥ 60 % der Tage |
| zeitweise schwächer (Schatten) | in einzelnen Stunden unter 80 %, nur Stunden mit ≥ 15 % der stärksten Stunde |
| gleichmäßig | alle Paneele ≥ 95 % |
| Aussetzer | Paneel ≤ 1 W, während die anderen im String ≥ 20 W liefern, ab 2 Stunden |
| heiß | Optimierer ≥ 75 °C |
| Optimierer und Wechselrichter stimmen | Abweichung bis 6 % |
| Verlust am Wechselrichter | über 12 % weniger als an den Optimierern |
| Licht auf der Zeitleiste | Anlage > 20 W |

## Entitäten

Am Gerät „PV-Anlage“:

| Entität | Wert | Schwelle |
|---|---|---|
| Optimierer gemeldet | Optimierer über 1 W; Attribute `gesamt`, `ausgefallen` | nur mit tigo_rs485 |
| Schwächstes Paneel | Label mit dem kleinsten Anteil am Median seines Strings; Attribute `anteil_am_median`, `schwach` (unter 80 %) | nur bei Licht: Median im String ≥ 50 W |
| Status des Wechselrichters | `wartet`, `prueft`, `am_netz`, `notstrom`, `fehler_behebbar`, `fehler_dauerhaft`, `update`, `selbstladung`, `anderer` (Diagnose) | Codes 0–7 von ZCS Azzurro |
| Problem | an bei Fehler des Wechselrichters (Code 4, 5) oder einem Optimierer ≤ 1 W bei Licht; Attribut `probleme` | wie oben |

Aktualisiert wird alle 30 Sekunden.

## Bekannte Grenzen

- Noch nie an der echten Anlage gelaufen. Die Tests laufen mit erfundenen Werten.
- Die Zeitleiste und frühere Tage brauchen die Statistik des Recorders; 5-Minuten-Werte hebt Home Assistant 10 Tage auf, danach springen Stundenwerte ein.
- Benachrichtigungen bringt Solar nicht selbst mit; dafür den Sensor „Problem“ in einer Automation nutzen.

## Entfernen

Eintrag löschen, dann in HACS entfernen. Die gespeicherte Anordnung wird mit dem Eintrag gelöscht.

## Entwicklung

```bash
pytest tests -q && node --test tests/*.mjs
ruff check custom_components tests dev && ruff format --check custom_components && mypy
python dev/build_translations.py
python dev/brand.py
python dev/ha_sandbox.py /tmp/ha-shots
```

## Stand

Version 0.1.0b1. 23 Python-Tests und 21 Node-Tests.
