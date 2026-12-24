// Tests der Karte fürs Dashboard (solar-karten.js).
process.env.TZ = "Europe/Berlin";
globalThis.HTMLElement = class {};
globalThis.customElements = { get: () => undefined, define: () => {} };

import assert from "node:assert/strict";
import { test } from "node:test";

const k = await import("../custom_components/solar/frontend/solar-karten.js");
const panel = await import("../custom_components/solar/frontend/solar-panel.js");

const STEP = 300e3;
const tag = (iso) => new Date(iso).getTime();

test("kartenConfig: Standardwerte und unbekannte Messgrößen", () => {
  assert.deepEqual(k.kartenConfig({ type: "custom:solar-paneele-card" }), { titel: "Paneele", messgroesse: "power", nurJetzt: false });
  assert.deepEqual(k.kartenConfig({ titel: " Dach ", messgroesse: "current", nur_jetzt: true }), { titel: "Dach", messgroesse: "current", nurJetzt: true });
  assert.equal(k.kartenConfig({ messgroesse: "quatsch" }).messgroesse, "power");
  // jede Messgröße der Karte gibt es auch auf den Kacheln des Panels
  for (const { key } of panel.PV_TILE_METRICS) assert.equal(k.kartenConfig({ messgroesse: key }).messgroesse, key);
});

test("startRaster: ohne gewählte Uhrzeit die Spitze des Tages, Lücken zählen nicht", () => {
  const day = tag("2026-12-20T00:00:00+01:00");
  const total = new Array(288).fill(null);
  total[100] = 400;
  total[140] = 900;
  total[150] = 700;
  assert.equal(k.startRaster({ i0: 96, last: 192, total, set: { t0: day, step: STEP, day } }), 140);
});

test("startRaster: gleiche Uhrzeit an einem anderen Tag, begrenzt auf die Zeitleiste", () => {
  const day = tag("2026-12-20T00:00:00+01:00");
  const d = { i0: 96, last: 192, total: [], set: { t0: day, step: STEP, day } };
  assert.equal(k.startRaster(d, 12 * 60), 144);
  assert.equal(k.startRaster(d, 5 * 60), 96);
  assert.equal(k.startRaster(d, 20 * 60), 192);
});

test("startRaster: am Tag der Zeitumstellung bleibt 12 Uhr 12 Uhr", () => {
  const day = tag("2026-10-25T00:00:00+02:00"); // 25 Stunden
  const d = { i0: 0, last: 299, total: [], set: { t0: day, step: STEP, day } };
  assert.equal(k.minutenVon(day + k.startRaster(d, 12 * 60) * STEP), 12 * 60);
});

test("untertitel lässt fehlende Werte weg", () => {
  assert.equal(k.untertitel("Jetzt", "3,1 kW"), "Jetzt · 3,1 kW");
  assert.equal(k.untertitel("Jetzt", "–"), "Jetzt");
});

test("die Karte baut auf der Klasse des Panels auf", () => {
  const Paneele = k.paneeleKlasse(panel);
  assert.ok(Paneele.prototype instanceof panel.SolarPanel);
  // überschriebene Methoden muss es im Panel geben, sonst liefe die Karte nach einem Umbau still daneben
  const eigene = new Set(["constructor", "config", "_applyConfig", "_pickMetric", "_empty"]);
  for (const name of Object.getOwnPropertyNames(Paneele.prototype)) {
    if (!eigene.has(name)) assert.ok(name in panel.SolarPanel.prototype, name);
  }
});
