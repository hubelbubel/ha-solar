# Azzurro Solar

Panel „Azzurro Solar“ für Home Assistant: was das Dach gerade liefert, jedes Tigo-Paneel als Kachel an seinem Platz auf dem Dach, Verlauf, Vergleich zwischen Wechselrichter und Optimierern, eine Auswertung der letzten 7 Tage und ein CSV-Export. Solar liest den Wechselrichter ZCS Azzurro HYD selbst per Modbus TCP und rechnet Monats- und Jahreszähler, Eigenverbrauch, Autarkie und die Ersparnis mit den Strompreisen, die zur jeweiligen Zeit galten. Dazu Entitäten für Automationen und Benachrichtigungen. Solar ersetzt den Bereich „PV“ des Energy Hub, der sich ab 1.0 auf den PV-Überschuss konzentriert.

> [!WARNING]
> **Nutzung auf eigene Gefahr.** Privates, inoffizielles Projekt. Für Probleme, Fehlfunktionen oder Schäden an Geräten, Anlagen, Gebäuden oder anderen Dingen, die durch die Nutzung entstehen, wird keine Haftung und keine Verantwortung übernommen. Es gilt die MIT-Lizenz ohne jede Gewährleistung (siehe `LICENSE`).

## Was Solar braucht

| Quelle | Wofür | Nötig |
|---|---|---|
| ZCS Azzurro HYD per Modbus TCP (Solar liest selbst) | Leistung, MPPT, Status, Zähler des Wechselrichters | einer davon oder Tigo |
| oder Sensoren, die es schon gibt (etwa eine Modbus-YAML) | wie oben | einer davon oder Tigo |
| Integration `tigo_rs485` | Leistung, Spannung, Strom, Temperatur je Optimierer | einer davon oder Wechselrichter |
| Netzzähler mit Gesamtständen in kWh (etwa Tasmota MT6910) | Netzbezug, Einspeisung, Eigenverbrauch, Autarkie, Ersparnis | nein |
| Recorder (Standard in HA) | Verlauf, Bilanz und Ersparnis aus der Langzeitstatistik | ja |

Solar nutzt die gemeinsame Modbus-Verbindung von Home Assistant (keine eigene Bibliothek).

## Einrichtung

Einstellungen → Geräte & Dienste → Integration hinzufügen → „Azzurro Solar“. Es gibt nur einen Eintrag. Ändern: Eintrag → drei Punkte → „Neu konfigurieren“.

1. **Wechselrichter:** Adresse (etwa `192.168.20.20`), Port 502, Modbus-Adresse 1. Solar liest vor dem Anlegen den Status (Register 1028). Leer lassen, wenn Solar vorhandene Sensoren lesen soll.
2. **Quellen:** Netzzähler (Bezug und Einspeisung gesamt, vorgeschlagen `sensor.netz_bezug_gesamt` / `sensor.netz_einspeisung_gesamt`, sonst `sensor.stromverbrauch_haus_mt6910_total_in` / `_total_out`), Tigo-Strings an MPPT 1 und 2. Ohne Modbus stehen hier auch die Sensoren des Wechselrichters; ist der Energy Hub eingerichtet, ist seine Auswahl eingetragen.
3. **Optionen** (Eintrag → Zahnrad): Strompreise, Anschaffungskosten, Ersparnis vor der Aufzeichnung; Hausbild mit Live-Werten; zweite Dachfläche; ältere Zählerstatistik anhängen; Zählerstatistik reparieren.

Die Anordnung der Kacheln übernimmt Solar beim ersten Start aus dem Energy Hub.

### Register (Holding, aus der Modbus-YAML der Anlage)

| Register | Wert | Typ | Faktor | Entität |
|---|---|---|---|---|
| 1028 | Statuscode 0–7 | uint16 | 1 | `sensor.azzurro_status` |
| 1156 | Netzfrequenz | uint16 | 0,01 Hz | `sensor.azzurro_netz_frequenz` |
| 1412 / 1413 / 1414 | PV1 Spannung / Strom / Leistung | uint16 | 0,1 V / 0,01 A / 10 W | `sensor.azzurro_pv1_spannung`, `_pv1_strom`, `_pv1_leistung` |
| 1415 / 1416 / 1417 | PV2 Spannung / Strom / Leistung | uint16 | 0,1 V / 0,01 A / 10 W | `sensor.azzurro_pv2_…` (abgeschaltet) |
| – | PV-Leistung = PV1 + PV2 | – | – | `sensor.azzurro_pv_leistung` |
| 1668 / 1670 | Erzeugung heute / gesamt | uint32 | 0,01 / 0,1 kWh | `sensor.azzurro_erzeugung_heute`, `_gesamt` |
| 1672 / 1674 | Hausverbrauch heute / gesamt | uint32 | 0,01 / 0,1 kWh | `sensor.azzurro_hausverbrauch_heute`, `_gesamt` |
| 1676 / 1678 | Netzbezug heute / gesamt | uint32 | 0,01 / 0,1 kWh | `sensor.azzurro_netzbezug_heute`, `_gesamt` |
| 1680 / 1682 | Einspeisung heute / gesamt | uint32 | 0,01 / 0,1 kWh | `sensor.azzurro_netzeinspeisung_heute`, `_gesamt` |

Gelesen wird alle 10 Sekunden in vier Blöcken (1028, 1156, 1412–1417, 1668–1683). uint32: hohes Wort zuerst.

Schutz der Zähler: Ein Zähler darf nur steigen. Ein Lesefehler (0 oder Sprung nach unten) würde in der Statistik als Rücksetzen gelten und danach den ganzen Stand noch einmal zählen; Solar verwirft ihn, auch wenn der Zähler dazwischen kurz nicht erreichbar war. Gesamtzähler: 0 und Stände über 1 Mio. kWh gelten nie, höchstens 40 kW Anstieg seit dem letzten guten Stand (plus 1 kWh). Bleibt ein abgelehnter Stand 10 Minuten lang stimmig, gilt er doch (etwa nach einem Tausch des Geräts). Die Tageszähler setzt der Wechselrichter um Mitternacht zurück; das nimmt Solar zwischen 23 und 2 Uhr an.

### Ohne Modbus

| Feld | Beispiel (Azzurro-YAML) | Register |
|---|---|---|
| PV-Leistung | `sensor.pv_power` | 1414 |
| Status | `sensor.azzurro_status` | 1028 |
| MPPT 1 Leistung / Spannung / Strom | `sensor.pv_power`, `sensor.azzurro_pv1_spannung`, `sensor.azzurro_pv1_strom` | 1414, 1412, 1413 |
| MPPT 2 Leistung / Spannung / Strom | `sensor.azzurro_pv2_leistung`, `…_pv2_spannung`, `…_pv2_strom` | 1417, 1415, 1416 |
| Netzfrequenz | `sensor.azzurro_netz_frequenz` | 1156 |
| Erzeugung heute / gesamt | `sensor.pv_generation_today`, `sensor.pv_generation_total` | 1668, 1670 |
| Hausverbrauch, Netzbezug, Einspeisung heute / gesamt | `sensor.azzurro_…_heute`, `…_gesamt` | 1672–1682 |

Register 1414 ist die Leistung von PV1. Ohne Feld „PV-Leistung“ rechnet Solar die Summe der MPPT.

## Umzug von der Modbus-YAML und den Helfern

Home Assistant führt Verlauf und Langzeitstatistik unter der Entitäts-ID. Benennt man eine Entität im Entitätsregister um, zieht der Recorder beides auf die neue ID um, solange es die neue ID noch nicht gibt. Darauf baut der Umzug:

1. Backup anlegen.
2. Solar mit Modbus einrichten (oder neu konfigurieren). Entitäten, die einen Vorgänger haben, legt Solar noch nicht an.
3. Reparaturhinweis „Modbus-YAML des Wechselrichters entfernen“: den Abschnitt `azzurro_hyd` aus der YAML nehmen, Home Assistant neu starten. Die alten Entitäten **nicht** von Hand löschen.
4. Reparaturhinweis „Verlauf auf Solar übernehmen“ bestätigen. Solar benennt die alten Entitäten auf die neuen IDs um (der Verlauf wandert mit), entfernt die alten Einträge und die Helfer und legt seine Entitäten an.
5. Wo sich die ID ändert, Automationen, Templates, Dashboards, Energie-Dashboard und Energy Hub von Hand umstellen.

| Alt | Herkunft | Neu |
|---|---|---|
| `sensor.pv_power` | YAML, unique_id `pv_power` | `sensor.azzurro_pv1_leistung` |
| `sensor.pv_generation_today` | YAML, `pv_power_today` | `sensor.azzurro_erzeugung_heute` |
| `sensor.pv_generation_total` | YAML, `pv_power_total` | `sensor.azzurro_erzeugung_gesamt` |
| `sensor.azzurro_*` (13 weitere) | YAML | gleiche ID |
| `sensor.statistik_solarstrom_monatlich` | Helfer Verbrauchszähler | `sensor.solar_erzeugung_monat` |
| `sensor.statistik_solarstrom_jahrlich` | Helfer Verbrauchszähler | `sensor.solar_erzeugung_jahr` |
| `sensor.statistik_solarstrom_taglich` | Helfer Verbrauchszähler | entfällt (gleich `sensor.azzurro_erzeugung_heute`), Verlauf bleibt in der Datenbank |

### Energie-Dashboard

Das Energie-Dashboard merkt sich Statistik-IDs. Home Assistant stellt sie beim Umbenennen nicht um: nach dem Umzug dort `sensor.azzurro_erzeugung_gesamt` statt `sensor.pv_generation_total` eintragen; dessen Verlauf liegt dann schon darunter.

Gab es davor noch einen anderen Zähler (beim Nutzer `sensor.zp2es006n8c514_insgesamt_erzeugte_energie`), hängt **Optionen → Ältere Zählerstatistik anhängen** dessen Stundenwerte vor den Anfang des neuen Zählers:

| Schritt | Was passiert |
|---|---|
| Auswahl | Quelle: jede Statistik in Energie-Einheiten mit Summe; Ziel: ein Gesamtzähler von Solar oder ein gewählter Zähler für Netz, Akku oder Wallbox |
| Übernahme | nur Stunden vor der ersten Stunde des Ziels, auf Wunsch erst ab einem Tag; Einheit wird umgerechnet (Wh → kWh) |
| Anschluss | Summen so verschoben, dass die letzte alte Stunde bei der ersten Summe des Ziels endet; die Stunde des Wechsels zählt nicht |
| danach | im Energie-Dashboard nur noch das Ziel eintragen; die alte Statistik bleibt und lässt sich unter Entwicklerwerkzeuge → Statistik löschen |

Zweimal ausführen schadet nicht (beim zweiten Mal liegt nichts mehr davor). Die erste Stunde beginnt bei 0, damit das Energie-Dashboard den Anfangsstand nicht als Verbrauch zeigt; bei früher angehängten Statistiken holt das „Zählerstatistik reparieren“ nach. Schreibt in die Datenbank: vorher ein Backup.

### Zählerstatistik reparieren

Meldet ein Zähler kurz 0 oder Unsinn, hält Home Assistant das für einen Zählerwechsel und bucht beim Zurückspringen den ganzen Zählerstand noch einmal; im Energie-Dashboard stehen dann Tausende kWh in einem Monat. Dauert der Fehler nur Sekunden, sieht man ihn im Verlauf nicht, weil der nur den Stand am Stundenende zeigt. **Optionen → Zählerstatistik reparieren** sucht solche Stunden in der Summe:

| Fall | Erkannt an | korrigierter Zuwachs der Stunde |
|---|---|---|
| Einbruch auf 0, danach Rücksprung | Zuwachs über „Höchstens pro Stunde“ (Standard 20 kWh) | Zählerstand minus letzter glaubwürdiger Stand, wenn 0 bis 20 kWh, sonst 0 |
| Unsinnswert (z. B. 4 Mrd. kWh) | ebenso | 0 |
| Summe sinkt | Zuwachs unter 0 | wie oben |

Vor dem Ändern zeigt die Option die Zahl der Stunden, die Menge zu viel und die größten Fälle. Korrigiert wird in einem Rutsch: Stunden vor den 5-Minuten-Werten werden mit richtiger Summe neu geschrieben, ab dort verschiebt eine Anpassung beide Tabellen gemeinsam. Vorher und nachher wartet die Option, bis die Datenbank alle Aufträge erledigt hat (höchstens 5 Minuten, sonst Hinweis „Datenbank beschäftigt“), und liest die Summen frisch, damit nichts doppelt korrigiert wird. Die Kurve im Verlauf bleibt. Ein zweiter Lauf findet nichts mehr. Schreibt in die Datenbank: vorher ein Backup.

Erkannt werden die YAML-Sensoren an ihrer unique_id, die Helfer an ihrer Entitäts-ID. Die Werte der neuen Monats- und Jahreszähler rechnet Solar aus der Statistik des Gesamtzählers; ein stehengebliebener Helfer wird dabei richtiggestellt.

## Panel

Reiter in der schwebenden Leiste unten. Oben im Kopf steht der gezeigte Tag; Tageswerte und Verläufe folgen ihm, Live-Werte bleiben live. Direkt öffnen: `/solar?tab=history` (auch `jetzt`, `verlauf`, `vergleich`, `auswertung`, `ertrag`).

| Reiter | Inhalt |
|---|---|
| Jetzt | Hausbild mit Live-Werten, Kacheln je Optimierer (W, V oder A), „Anordnen“ wie auf dem Dach, Zeitleiste über den Tag zum Wischen, Kennwerte, „Woher die Werte kommen“ (je Größe Netzzähler oder Wechselrichter, mit Entität und Grund für einen Ersatz) |
| Verlauf | Anlage (Wechselrichter gegen Summe der Optimierer, Spannung, Strom) oder einzelne Paneele, 24 h, 48 h, 7 Tage |
| Vergleich | Wechselrichter und Optimierer je String, Ertrag je Paneel gegen den Median |
| Auswertung | Befunde der letzten 7 Tage, CSV-Export (4 Tabellen) |
| Ertrag | Amortisation (Anteil, erspart, offen, voraussichtliches Datum), Kurve der aufaddierten Ersparnis je Monat mit gestrichelter Prognose bis zur Anschaffung, Ersparnis heute, Jahr, 365 Tage, aktueller Preis, Vergleich mit dem Vorjahr, Stromkosten mit und ohne PV, Anteile von Akku und Wallbox, Tabelle je Jahr (Erzeugung, je kWp, Eigenverbrauch, Einspeisung, Quote, Autarkie, Ersparnis) |

### Hausbild

Das Bild zeigt das Haus des Entwicklers als Modell (Tag und Nacht), ohne Foto. Zur Nacht wechselt es, wenn die Sonne unter dem Horizont steht (`sun.sun`) und das Dach höchstens 30 W liefert. Die Schilder erscheinen nur für gewählte Sensoren; Tippen öffnet den Sensor.

| Schild | Quelle (Optionen → „Hausbild mit Live-Werten“) | Anzeige |
|---|---|---|
| Dach | PV-Leistung, Erzeugung heute | groß oben links |
| Netz | Leistung am Netzanschluss mit Vorzeichen | Bezug, eingespeist oder kein Bezug |
| Akku | Ladestand in %, Leistung mit Vorzeichen | lädt, gibt ab oder ruht |
| Auto | Leistung der Wallbox | lädt oder Aus |
| Haus | gerechnet: Dach + Netz (Bezug positiv) + Akku (Entladen positiv) − Wallbox | braucht den Netzsensor; „–“, solange ein gewählter Sensor keinen Wert hat |

Beträge unter 30 W gelten in der Anzeige als 0. Solange in den Optionen nichts gespeichert ist, gilt die Auswahl des Energy Hub, sonst `sensor.netz_leistung`, `sensor.marstek_venus_3_ac_power`, `sensor.marstek_venus_3_battery_soc` und `sensor.go_echarger_250562_nrg_12`, soweit vorhanden. Abschalten bringt den Satz zur Lage zurück.

### Karte für Dashboards

Dashboard bearbeiten → Karte hinzufügen → „Solar: Paneele“. Eine Ressource muss nicht eingetragen werden, Solar lädt die Karte selbst. Die Anordnung kommt aus dem Panel („Anordnen“).

```yaml
type: custom:solar-paneele-card
```

| Option | Werte | Standard |
|---|---|---|
| `titel` | Text | `Paneele` |
| `messgroesse` | `power` (W), `voltage_in` (V), `current` (A): womit die Karte beginnt | `power` |
| `nur_jetzt` | `true`: nur aktuelle Werte, ohne Zeitleiste und frühere Tage | `false` |

| Bedienung | Wirkung |
|---|---|
| Auf der Zeitleiste wischen | Paneele zu dieser Uhrzeit; heute springt die Karte beim Loslassen zurück auf jetzt |
| Pfeile | ein Tag zurück oder vor, bis zum ersten Tag mit Daten; die Uhrzeit bleibt stehen, beim ersten Mal ist es die Spitze des Tages |
| Paneel antippen | Sensor des Optimierers |
| Titel antippen | Solar |

Ablesen in den Diagrammen: Ein Tipp zeigt die Werte und lässt sie stehen, waagrecht wischen verschiebt, ein Tipp auf dieselbe Stelle schließt. Mit der Maus folgt die Ablesung dem Zeiger.

Rechnungen im Reiter Ertrag (je Preisabschnitt mit dem Preis, der damals galt):

| Größe | Rechnung |
|---|---|
| Vorjahr | Monat und Jahr bis heute gegen denselben Zeitraum ein Jahr früher; leer, wenn das Vorjahr nicht erfasst ist |
| Je kWp | Erzeugung im Jahr ÷ Anlagenleistung (Optionen → „Anlagenleistung, Akku und Wallbox“) |
| Verbrauch | Eigenverbrauch + Netzbezug − Akku laden + Akku entladen |
| Kosten ohne PV | Verbrauch × Bezugspreis |
| Kosten mit PV | Netzbezug × Bezugspreis − Einspeisung × Vergütung |
| Akku | Entladen × Bezugspreis − Laden × Vergütung (Laden nur aus PV) |
| Wallbox mit Sonne | je Stunde Ladung × (1 − Netzbezug ÷ Verbrauch); Wert × Bezugspreis; Schätzung |

Prognose im Reiter Ertrag: offener Betrag ÷ Ersparnis der letzten 365 Tage, also gleichmäßig zu den heutigen Mengen und Preisen fortgeschrieben; über 60 Jahre gilt als „keine Prognose“. Die Monate rechnet Solar aus der Langzeitstatistik mit den Preisen, die damals galten, und merkt sie sich eine Stunde.

Schwellen der Auswertung (`PV_LIMITS` im Panel, Setzungen dieses Projekts):

| Befund | Bedingung |
|---|---|
| Tag zählt | mittleres Paneel ≥ 0,15 kWh |
| dauerhaft schwächer | unter 90 % des Medians der Vergleichsgruppe an ≥ 60 % der Tage |
| zeitweise schwächer (Schatten) | in einzelnen Stunden unter 80 %, nur Stunden mit ≥ 15 % der stärksten Stunde |
| gleichmäßig | alle Paneele ≥ 95 % |
| Aussetzer | Paneel ≤ 1 W, während die anderen der Vergleichsgruppe ≥ 20 W liefern, ab 2 Stunden |
| heiß | Optimierer ≥ 75 °C |
| Optimierer und Wechselrichter stimmen | Abweichung bis 6 % |
| Verlust am Wechselrichter | über 12 % weniger als an den Optimierern |
| Licht auf der Zeitleiste | Anlage > 20 W |

Vergleichsgruppe ist der String. Liegen Paneele auf einer anderen Dachfläche (etwa Nordseite), lassen sie sich unter Optionen → „Zweite Dachfläche“ auswählen und benennen; Solar vergleicht sie dann nur untereinander, die übrigen ebenso. Das gilt für Kacheln, Vergleich, Auswertung, CSV-Export und Entitäten. Der Abgleich mit dem Wechselrichter bleibt je String. Liefert die zweite Fläche als Ganzes nichts, meldet Solar das nicht als Ausfall, weil sie bei tiefer Sonne normal dunkel ist.

## Entitäten

Am Gerät „PV-Anlage“:

| Entität | Wert | Schwelle |
|---|---|---|
| Optimierer gemeldet | Optimierer über 1 W; Attribute `gesamt`, `ausgefallen` | nur mit tigo_rs485 |
| Schwächstes Paneel | Label mit dem kleinsten Anteil am Median seiner Vergleichsgruppe; Attribute `anteil_am_median`, `schwach` (unter 80 %) | nur bei Licht: Median der Vergleichsgruppe ≥ 50 W |
| Status des Wechselrichters | `wartet`, `prueft`, `am_netz`, `notstrom`, `fehler_behebbar`, `fehler_dauerhaft`, `update`, `selbstladung`, `anderer` (Diagnose) | Codes 0–7 von ZCS Azzurro |
| Problem | an bei Fehler des Wechselrichters (Code 4, 5) oder einem Optimierer ≤ 1 W bei Licht; Attribut `probleme` | wie oben |

Am Gerät „Wechselrichter“ (nur mit Modbus): die Register oben.

### Bilanz

Aus der Langzeitstatistik der Gesamtzähler, alle 5 Minuten neu abgefragt, dazwischen um den Zuwachs der Zähler ergänzt. Innerhalb eines Zeitraums steigen die Zähler nur. Zeiträume: heute (ab 0 Uhr), Monat (ab dem 1.), Jahr (ab 1. Januar).

Bezug und Einspeisung kommen vom Netzzähler. Der Zähler des Wechselrichters springt nur ein, wenn beim Netzzähler die Entität fehlt oder für den Zeitraum keine Statistik da ist. Welche Quelle gilt, steht im Panel unter „Woher die Werte kommen“ und an jedem Bilanzsensor in den Attributen `quelle` und `zaehler`.

| Entität | Rechnung | Quelle | Zeiträume |
|---|---|---|---|
| `sensor.solar_erzeugung_monat`, `_jahr` | Änderung „Erzeugung gesamt“ | Wechselrichter | Monat, Jahr |
| `sensor.solar_netzbezug_*` | Änderung „Bezug gesamt“ | Netzzähler | heute, Monat, Jahr (Jahr abgeschaltet) |
| `sensor.solar_einspeisung_*` | Änderung „Einspeisung gesamt“ | Netzzähler | heute, Monat, Jahr (Jahr abgeschaltet) |
| `sensor.solar_eigenverbrauch_*` | Erzeugung − Einspeisung (ins Haus oder in den Akku) | beide | heute, Monat, Jahr |
| `sensor.solar_eigenverbrauchsquote_*` | Eigenverbrauch ÷ Erzeugung, in % | beide | heute, Monat, Jahr |
| `sensor.solar_autarkie_*` | Eigenverbrauch ÷ (Eigenverbrauch + Netzbezug), in % | beide | heute, Monat, Jahr |
| `sensor.solar_verbrauch_*` | Eigenverbrauch + Netzbezug (Haus und Akku) | beide | heute, Monat, Jahr |

### Ersparnis

Nur mit Strompreisen in den Optionen. Eine Zeile je Preiswechsel: `TT.MM.JJJJ Bezugspreis Vergütung` in Cent je kWh, etwa:

```
01.05.2023 32,5 8,2
01.01.2025 29 7,9
```

Die erste Zeile ist der Start der Rechnung. Für jeden Abschnitt zwischen zwei Preiswechseln gilt:

| Größe | Rechnung |
|---|---|
| Ersparnis | Eigenverbrauch × Bezugspreis + Einspeisung × Vergütung |
| Einspeisung | Netzzähler; fehlt dessen Statistik im Abschnitt, der Zähler des Wechselrichters |
| Ersparnis gesamt | Summe aller Abschnitte + „Ersparnis vor der Aufzeichnung“ |
| Amortisation | Ersparnis gesamt ÷ Anschaffungskosten, in % |
| voraussichtlich abbezahlt | offener Betrag ÷ Ersparnis der letzten 365 Tage |

| Entität | Wert |
|---|---|
| `sensor.solar_ersparnis_heute`, `_jahr`, `_gesamt` | € (gesamt mit Attribut `abschnitte` je Preis) |
| `sensor.solar_amortisation` | %, Attribute `anschaffungskosten`, `ersparnis`, `offen`, `ersparnis_letzte_365_tage`, `voraussichtlich_abbezahlt` |

Gerechnet wird rückwirkend, soweit die Langzeitstatistik reicht (Home Assistant hebt Stundenwerte unbegrenzt auf). Was davor lag, gehört in „Ersparnis vor der Aufzeichnung“.

Aktualisiert wird alle 10 Sekunden, die Bilanz alle 5 Minuten.

## Bekannte Grenzen

- Noch nie an der echten Anlage gelaufen. Die Tests laufen mit erfundenen Werten und einem simulierten Wechselrichter.
- Die Register stammen aus der Modbus-YAML, die an der Anlage lief; weitere (Temperatur, Netzleistung live) erst nach einer Probelesung.
- Eigenverbrauch zählt, was in den Akku ging, ohne Verluste beim Laden und Entladen.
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

## Diagnose

Die Diagnose-Datei (Einstellungen → Geräte & Dienste → Solar → ⋮ → Diagnose herunterladen) reicht für eine Fehlersuche ohne weitere Angaben:

| Inhalt | Umfang |
|---|---|
| Solar | Rohwerte des Wechselrichters, Optimierer, Bilanz mit Herkunft, Ertrag je Monat |
| Entitäten | eigene und gewählte mit Zustand, Attributen und Gerät; fehlende mit ähnlichen Namen |
| Verlauf | 48 Stunden, Zahlen als Viertelstunden-Mittel, höchstens 80 Entitäten |
| Statistik | Tageswerte der letzten 14 Tage |
| Automationen, Skripte | die eine dieser Entitäten benutzen, mit Konfiguration |
| Protokoll | Warnungen und Fehler seit dem Start von Home Assistant, höchstens 30 |

Geschwärzt sind IP- und MAC-Adressen, Zugangsdaten, E-Mail-Adressen und Standort. Vor dem Veröffentlichen, etwa in einem Issue, trotzdem durchsehen: Der Verlauf zeigt, wann jemand zu Hause war.

## Stand

Version 0.5.0. 71 Python-Tests und 38 Node-Tests.
