# Änderungen

## 0.5.3 – 02.01.2027

- Behoben: Der Schutz vor falschen Zählerständen des Wechselrichters vergaß beim Neustart die letzten guten Stände. Ein falscher erster Wert konnte deshalb die Statistik verderben. Die Stände werden jetzt gespeichert.
- Meldet ein Sensor eine unsinnige Zahl („nan“), zählt das wie kein Messwert.

## 0.5.2 – 27.12.2026

- Behoben: In der iPhone-App verschwand die Tagesauswahl beim Scrollen hinter der Statusleiste. Der Kopf mit Tagesauswahl, Menü und Einstellungen bleibt jetzt darunter stehen.

## 0.5.1 – 24.12.2026

- Behoben: Im Reiter „Jetzt“ sprang die Seite beim Scrollen hin und her. Der Satz unter dem Hausbild wechselte mit den Messwerten seine Länge und verschob alles darunter.
- Während des Scrollens zeichnet Solar nichts mehr neu; kurz danach stehen die neuesten Werte da. Änderungen fremder Geräte lösen kein Neuzeichnen mehr aus.

## 0.5.0 – 24.12.2026

- Neu im Reiter „Jetzt“: das Haus als plastisches Bild, bei Tag und bei Nacht, mit den Live-Werten für Dach, Haus, Netz, Akku und Auto. Tippen auf einen Wert öffnet seinen Sensor.
- Die Sensoren für Netz, Akku und Wallbox übernimmt Solar aus dem Energy Hub. Ändern oder abschalten: Solar → Zahnrad → „Hausbild mit Live-Werten“.
- Der Verbrauch des Hauses ist gerechnet: Dach + Netzbezug + Akku-Entladung − Einspeisung − Akku-Ladung − Wallbox.
- Neu: Paneele auf einer zweiten Dachfläche, etwa der Nordseite, vergleicht Solar nur noch untereinander. So gelten sie nicht mehr als schwach, nur weil sie weniger Sonne haben. Einstellen: Solar → Zahnrad → „Zweite Dachfläche (Nordseite)“.

## 0.4.0 – 24.12.2026

- Neu: Karte „Solar: Paneele“ für Dashboards. Sie zeigt jedes Paneel an seinem Platz auf dem Dach, mit Umschalter W/V/A, Zeitleiste über den Tag und Pfeilen für frühere Tage.
- An einem früheren Tag bleibt die gewählte Uhrzeit stehen, auch beim Weiterblättern. So lassen sich Tage zur selben Uhrzeit vergleichen.
- Tippen auf ein Paneel öffnet seinen Sensor, Tippen auf den Titel öffnet Solar.
- Hinzufügen: Dashboard bearbeiten → Karte hinzufügen → „Solar: Paneele“. Nach dem Update Home Assistant neu starten und die App einmal neu laden.

## 0.3.5 – 22.12.2026

- „Ältere Zählerstatistik anhängen“ geht jetzt auch an die gewählten Zähler für Akku und Wallbox. So lässt sich etwa ein selbst gerechneter Akku-Zähler durch den des Akkus ersetzen, ohne den Verlauf zu verlieren.
- Akku und Wallbox: Vorgeschlagen werden nur noch Zähler, für die Home Assistant eine Statistik führt. Beim go-e steht der Gesamtzähler `…_eto` vorn.
- Netzzähler: Vorgeschlagen werden zuerst `sensor.netz_bezug_gesamt` und `sensor.netz_einspeisung_gesamt`.

## 0.3.4 – 22.12.2026

- Die Diagnose-Datei reicht jetzt für eine Fehlersuche ohne Rückfragen: mit Rohwerten des Wechselrichters und der Ertragsrechnung je Monat.
- Dazu gehören jetzt: alle eigenen und gewählten Entitäten mit Werten, der Verlauf der letzten 48 Stunden, Tageswerte der letzten 14 Tage, Automationen, die diese Entitäten benutzen, und Warnungen und Fehler aus dem Protokoll von Home Assistant.
- Gewählte Entitäten, die es nicht mehr gibt, stehen mit ähnlich heißenden Vorschlägen darin.
- Die Datei lässt sich auch herunterladen, wenn die Einrichtung gerade scheitert. Adressen, Zugangsdaten und Standort sind geschwärzt.

## 0.3.3 – 22.12.2026

- Neu im Reiter „Jetzt“: „Woher die Werte kommen“ zeigt für Erzeugung, Bezug und Einspeisung, ob Netzzähler oder Wechselrichter gilt, mit Entität. Springt der Wechselrichter für den Netzzähler ein, steht der Grund dabei. Die Bilanzsensoren haben dafür die Attribute „quelle“ und „zaehler“.
- Behoben: Die Kacheln im Reiter „Jetzt“ nahmen Bezug und Einspeisung vom Wechselrichter, die Bilanz vom Netzzähler. Jetzt nehmen beide den Netzzähler.
- Diagramme: Ein Tipp zeigt die Werte und lässt sie stehen, Wischen verschiebt, ein zweiter Tipp schließt. Auch in den Kurven im Reiter „Ertrag“.
- Zähler des Wechselrichters: Falsche Stände werden auch nach einem kurzen Ausfall erkannt und nicht mehr in die Statistik übernommen.
- „Ältere Zählerstatistik anhängen“ beginnt bei 0. „Zählerstatistik reparieren“ findet auch den falschen Anfangswert früher angehängter Statistiken.

## 0.3.2 – 20.12.2026

- Neu: Verbrauch heute, Monat und Jahr (Eigenverbrauch + Netzbezug). Ersetzt einen Verbrauchszähler-Helfer für den gesamten Stromverbrauch.

## 0.3.1 – 20.12.2026

- „Ältere Zählerstatistik anhängen“ geht jetzt auch an die gewählten Netzzähler (Bezug und Einspeisung) und kann erst ab einem Tag übernehmen (für Zähler, die vorher etwas anderes gemessen haben).
- Hat der gewählte Netzzähler keine Statistik (etwa ein Tasmota-Sensor ohne Einheit), nehmen Bilanz, Ersparnis und Ertrag Einspeisung und Bezug vom Wechselrichter; das Panel weist darauf hin.
- Ertrag und Ersparnis: Fehlen für einen Zeitraum die Werte des Netzzählers, gilt jetzt die Einspeisung des Wechselrichters. Vorher zählte die Einspeisung dann als 0 und der Eigenverbrauch war zu hoch.
- Monate vor der ersten Aufzeichnung erscheinen nicht mehr als 0 kWh; ein negativer Monat (Fehler in der Statistik) zählt nicht mehr mit.
- Hinweis im Reiter „Ertrag“, wenn ein gewählter Zähler keine Statistik hat; leere Felder zeigen „–“ statt 0.

## 0.3.0 – 20.12.2026

- Neuer Reiter „Ertrag“ im Panel: wie viel der Anlage schon abbezahlt ist, voraussichtliches Datum der Amortisation, Kurve der Ersparnis seit Inbetriebnahme mit Prognose und eine Tabelle je Jahr mit Erzeugung, Ertrag je kWp, Eigenverbrauch, Einspeisung, Eigenverbrauchsquote, Autarkie und Ersparnis.
- Im Reiter „Ertrag“ außerdem: Vergleich mit dem Vorjahr (Monat und Jahr bis heute, Erzeugung je Monat als Balken), Stromkosten mit und ohne PV, Anteil des Akkus an der Ersparnis und wie viel die Wallbox mit Sonne geladen hat.
- Optionen: „Anlagenleistung, Akku und Wallbox“ mit Vorschlägen für Marstek und go-e.

## 0.2.2 – 20.12.2026

- „Zählerstatistik reparieren“ korrigiert jetzt alle Stunden in einem Rutsch und wartet auf die Datenbank. Mehrfaches Ausführen korrigiert nichts mehr doppelt; was frühere Läufe zu viel oder zu wenig angepasst haben, gleicht ein neuer Lauf aus.

## 0.2.1 – 20.12.2026

- Optionen: „Zählerstatistik reparieren“ findet Stunden, in denen ein kurzer Lesefehler den ganzen Zählerstand doppelt ins Energie-Dashboard gebracht hat, zeigt sie und korrigiert die Summen.

## 0.2.0 – 19.12.2026

- Neuer Name „Azzurro Solar“.
- Liest den ZCS Azzurro HYD selbst per Modbus TCP; die Modbus-YAML ist nicht mehr nötig. Zähler sind gegen Lesefehler geschützt.
- Neu: PV-Leistung (PV1 + PV2), Erzeugung Monat und Jahr, Netzbezug, Einspeisung, Eigenverbrauch, Eigenverbrauchsquote und Autarkie für heute, Monat und Jahr, aus dem Netzzähler.
- Neu: Ersparnis heute, Jahr und gesamt mit Strompreisen, die sich ändern dürfen, rückwirkend aus der Statistik; Amortisation mit voraussichtlichem Datum.
- Reparaturhinweis übernimmt Verlauf und Statistik der Modbus-YAML und der Verbrauchszähler-Helfer auf die neuen Entitäten.
- Optionen: die Statistik eines älteren Zählers vor den neuen hängen, damit im Energie-Dashboard ein Zähler reicht.

## 0.1.0 – 18.12.2026

- Erste Version: der PV-Bereich aus dem Energy Hub als eigenes Panel „Solar“ im Design „Anthrazit & Gold“.
- Reiter Jetzt, Verlauf, Vergleich und Auswertung in der schwebenden Leiste unten, der gezeigte Tag oben im Kopf.
- Kacheln je Tigo-Optimierer mit W/V/A und Anordnung wie auf dem Dach; die Anordnung aus dem Energy Hub wird übernommen.
- Einrichtung übernimmt die Sensoren des Energy Hub oder schlägt die Namen der Azzurro-Modbus-Konfiguration vor.
- Entitäten „Optimierer gemeldet“, „Schwächstes Paneel“, „Status des Wechselrichters“ und „Problem“ für Automationen.
- CSV-Export mit Wechselrichter, Optimierern und Tageswerten.
