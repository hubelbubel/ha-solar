// Tests der Rechenfunktionen für den Bereich PV. Aufruf:  node --test tests/*.mjs
process.env.TZ = "Europe/Berlin";
globalThis.HTMLElement = class {};
globalThis.customElements = { get: () => undefined, define: () => {} };

import assert from "node:assert/strict";
import { test } from "node:test";

const m = await import("../custom_components/solar/frontend/solar-panel.js");

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);
const HOUR = 3600e3;
const T0 = new Date("2026-11-16T00:00:00+01:00").getTime();

test("inverterStatus übersetzt die Codes von ZCS Azzurro und Sofar", () => {
  assert.deepEqual(m.inverterStatus("2"), { code: 2, text: "Am Netz", fault: false, ok: true });
  assert.equal(m.inverterStatus("0").text, "Wartet");
  assert.equal(m.inverterStatus("4.0").fault, true);
  assert.equal(m.inverterStatus("5").text, "Dauerhafter Fehler");
  assert.equal(m.inverterStatus("9").text, "Code 9");
  assert.equal(m.inverterStatus("Normalbetrieb").ok, true);
  assert.equal(m.inverterStatus("Störung").fault, true);
  assert.equal(m.inverterStatus("unavailable"), null);
});

test("median", () => {
  assert.equal(m.median([3, 1, 2]), 2);
  assert.equal(m.median([4, null, 1, 3, 2]), 2.5);
  assert.equal(m.median([null]), null);
});

const layout = (strings) => ({
  panels: Object.entries(strings).flatMap(([s, labels]) => labels.map((label) => ({ label, string: s === "-" ? null : s, entities: {} }))),
  strings: Object.keys(strings).filter((s) => s !== "-").map((name) => ({ name, entities: {} })),
});

test("pvStrings: ein String gehört zu MPPT 1, sobald es MPPT 1 gibt", () => {
  const one = layout({ A: ["A1", "A2"] });
  assert.deepEqual(m.pvStrings(one, {}, { ent_mppt1_power: "sensor.pv_power" }), [
    { name: "A", panels: ["A1", "A2"], mppt: 1, flaechen: [{ name: null, panels: ["A1", "A2"] }] },
  ]);
  assert.equal(m.pvStrings(one, {}, {})[0].mppt, null);
  // Spannung und Strom reichen auch
  assert.equal(m.pvStrings(one, {}, { ent_mppt1_voltage: "v", ent_mppt1_current: "i" })[0].mppt, 1);
});

test("pvStrings: Zuordnung aus den Einstellungen, sonst zwei Strings auf zwei MPPTs", () => {
  const two = layout({ A: ["A1"], B: ["B1"], "-": ["X"] });
  const ent = { ent_mppt1_power: "p1", ent_mppt2_power: "p2" };
  const set = m.pvStrings(two, { tigo_string_mppt1: "b", tigo_string_mppt2: "A" }, ent);
  assert.deepEqual(set.map((s) => [s.name, s.mppt]), [["A", 2], ["B", 1], [null, null]]);
  // Ohne Einstellung und mit Paneelen ohne String: keine Annahme
  assert.deepEqual(m.pvStrings(two, {}, ent).map((s) => s.mppt), [null, null, null]);
  const clean = layout({ A: ["A1"], B: ["B1"] });
  assert.deepEqual(m.pvStrings(clean, {}, ent).map((s) => s.mppt), [1, 2]);
});

test("pvGridPlace: ohne Anordnung je String eigene Zeilen, umgebrochen nach cols", () => {
  const pos = m.pvGridPlace([["A1", "A2", "A3"], ["B1"]], {}, 2);
  assert.deepEqual(pos, { A1: [0, 0], A2: [0, 1], A3: [1, 0], B1: [2, 0] });
  // 16 Optimierer an einem String: zwei Zeilen zu acht
  const labels = Array.from({ length: 16 }, (_x, i) => `A${i + 1}`);
  const sixteen = m.pvGridPlace([labels]);
  assert.deepEqual([sixteen.A8, sixteen.A9, sixteen.A16], [[0, 7], [1, 0], [1, 7]]);
});

test("pvGridPlace: gespeicherte Plätze bleiben, Neue und Doppelte kommen darunter", () => {
  const saved = { A1: [1, 3], A2: [1, 3], A3: [0, 0], weg: [5, 5], B1: "kaputt", B2: [-1, 0], B3: [0, 1.5] };
  const pos = m.pvGridPlace([["A1", "A2", "A3"], ["B1", "B2", "B3"]], saved, 2);
  assert.deepEqual(pos, { A1: [1, 3], A3: [0, 0], A2: [2, 0], B1: [3, 0], B2: [3, 1], B3: [4, 0] });
  assert.equal(Object.hasOwn(pos, "weg"), false);
  // Labels wie Eigenschaften von Objekten stören nicht
  assert.deepEqual(m.pvGridPlace([["constructor"]], {}), { constructor: [0, 0] });
});

test("pvGridMove: verschieben, tauschen, Rand und Ursprung", () => {
  const pos = { A1: [0, 0], A2: [0, 1], A3: [1, 0] };
  assert.deepEqual(m.pvGridMove(pos, "A3", 1, 1), { A1: [0, 0], A2: [0, 1], A3: [1, 1] });
  assert.deepEqual(m.pvGridMove(pos, "A1", 0, 1), { A1: [0, 1], A2: [0, 0], A3: [1, 0] });
  // links vor das Raster (Spalte -1): alles rückt nach rechts
  assert.deepEqual(m.pvGridMove(pos, "A2", 0, -1), { A1: [0, 1], A2: [0, 0], A3: [1, 1] });
  // obere Zeile wird leer: alles rückt nach oben
  assert.deepEqual(m.pvGridMove({ A1: [0, 0], A2: [1, 0] }, "A1", 1, 1), { A1: [0, 1], A2: [0, 0] });
  assert.deepEqual(m.pvGridMove(pos, "X9", 3, 3), pos);
  assert.deepEqual(pos, { A1: [0, 0], A2: [0, 1], A3: [1, 0] }, "Eingabe bleibt unverändert");
});

test("gridTrackAt: Spur unter dem Zeiger, Lücke halb und halb", () => {
  const sizes = [50, 50, 50];
  assert.equal(m.gridTrackAt(sizes, 10, -30), 0);
  assert.equal(m.gridTrackAt(sizes, 10, 54), 0);
  assert.equal(m.gridTrackAt(sizes, 10, 56), 1);
  assert.equal(m.gridTrackAt(sizes, 10, 125), 2);
  assert.equal(m.gridTrackAt(sizes, 10, 999), 2);
});

/** Drei Tage mit Stundenwerten. Sonne von 8 bis 16 Uhr, 300 W je Paneel zur Mittagszeit. */
function scenario() {
  const n = 72;
  const sun = (b) => {
    const hr = b % 24;
    return hr >= 8 && hr < 16 ? Math.sin(((hr - 8 + 0.5) / 8) * Math.PI) : 0;
  };
  const base = Array.from({ length: n }, (_x, b) => 300 * sun(b));
  const mk = (label, f = () => 1, minF = null) => ({
    label, string: "A",
    power: base.map((v, b) => v * f(b)),
    powerMin: base.map((v, b) => (minF ? minF(b, v) : v * 0.9 * f(b))),
    tempMax: base.map((v) => (v > 0 ? 20 + v / 30 : null)),
  });
  const panels = [
    mk("A1"),
    mk("A2", () => 1, (b, v) => ([10, 11, 35].includes(b) ? 0 : v * 0.9)), // Aussetzer in drei Stunden
    mk("A3", (b) => (b % 24 >= 13 && b % 24 < 16 ? 0.5 : 1)), // nachmittags Schatten
    mk("A4", () => 0.8), // dauerhaft schwächer
    mk("A5"),
  ];
  const sumAt = (b) => panels.reduce((s, p) => s + p.power[b], 0);
  const inv = Array.from({ length: n }, (_x, b) => sumAt(b) * 0.97);
  return { t0: T0, step: HOUR, n, panels, strings: [{ name: "A", mppt: 1, panels: panels.map((p) => p.label), inv }], total: inv };
}

test("pvAnalysis: Energie je Tag, Verhältnis zum Median, Schatten, Aussetzer, Abgleich", () => {
  const a = m.pvAnalysis(scenario());
  assert.equal(a.days.length, 3);
  const by = Object.fromEntries(a.panels.map((p) => [p.label, p]));
  near(by.A4.ratio, 0.8);
  assert.equal(by.A4.below, 3);
  assert.equal(by.A4.validDays, 3);
  near(by.A1.ratio, 1);
  assert.deepEqual([by.A3.shade.from, by.A3.shade.to], [13, 16]);
  near(by.A3.shade.ratio, 0.5);
  assert.equal(by.A1.shade, null);
  assert.equal(by.A2.dropouts, 3);
  assert.equal(by.A1.dropouts, 0);
  near(by.A1.tempMax, 20 + (300 * Math.sin((3.5 / 8) * Math.PI)) / 30);
  const s = a.strings[0];
  near(s.dev, 1 / 0.97 - 1);
  near(a.tigoDays[0] * 0.97, a.invDays[0]);
});

test("pvFindings: dauerhaft schwächer, Schatten, Aussetzer, Abgleich, Ertrag", () => {
  const a = m.pvAnalysis(scenario());
  const f = m.pvFindings(a, { count: 2, minutes: 25 });
  const titles = f.map((x) => x.title);
  assert.ok(titles.includes("Der Wechselrichter meldete einen Fehler"));
  assert.ok(titles.includes("Paneel A4 liefert dauerhaft weniger"));
  assert.ok(titles.includes("Paneel A3 fällt zwischen 13 und 16 Uhr ab"));
  assert.ok(titles.includes("Optimierer A2 meldet sich zeitweise nicht"));
  assert.ok(titles.includes("Optimierer und Wechselrichter stimmen überein"));
  assert.ok(titles.some((t) => t.startsWith("PV-Ertrag")));
  assert.ok(!titles.includes("Alle Paneele liefern gleichmäßig"));
  assert.ok(f.every((x) => ["warn", "good", "info"].includes(x.tone) && x.area === "PV"));
  // A4 wird nicht zusätzlich als zeitweise verschattet gemeldet
  assert.ok(!titles.some((t) => t.startsWith("Paneel A4 fällt")));
});

test("pvFindings: gleichmäßige Anlage, Verlust am Wechselrichter", () => {
  const sc = scenario();
  sc.panels = sc.panels.map((p) => ({ ...p, power: sc.panels[0].power, powerMin: sc.panels[0].powerMin }));
  sc.strings[0].inv = sc.strings[0].inv.map((v) => v * 0.8);
  const titles = m.pvFindings(m.pvAnalysis(sc)).map((x) => x.title);
  assert.ok(titles.includes("Alle Paneele liefern gleichmäßig"));
  assert.ok(titles.some((t) => t.startsWith("Am Wechselrichter kommt")));
  assert.ok(!titles.some((t) => t.includes("Fehler")));
});

test("buildPvExport: vier Tabellen, Nachtzeilen entfallen, erster Teiltag ohne Zähler", () => {
  const sc = scenario();
  const t0 = T0 + 6 * HOUR; // der erste Tag liegt nur zum Teil im Zeitraum
  const n = sc.n - 6;
  const cut = (arr) => arr.slice(6);
  const panels = sc.panels.map((p) => ({ label: p.label, string: "A", entities: { power: `sensor.panel_${p.label}_power` },
    values: { power: cut(p.power), temperature: cut(p.tempMax) } }));
  const analysis = m.pvAnalysis({ t0, step: HOUR, n, panels: panels.map((p) => ({ label: p.label, string: "A", power: p.values.power })),
    strings: [{ name: "A", mppt: 1, panels: panels.map((p) => p.label), inv: cut(sc.total) }], total: cut(sc.total) });
  const day = (i) => T0 + i * 24 * HOUR;
  const built = m.buildPvExport({
    version: "test", created: t0 + n * HOUR, t0, step: HOUR, n,
    system: [{ name: "wr_pv_leistung_w", entity: "sensor.pv", unit: "W", values: cut(sc.total) }],
    panels, analysis,
    counters: { pv: { [day(0)]: 99, [day(1)]: 10.5 }, load: { [day(0)]: 50, [day(1)]: 20 } },
    faultsByDay: { [day(1)]: 12 }, settings: { zuordnung: "A=MPPT 1" }, entities: { ent_pv_power: "sensor.pv" },
  });
  const lines = built.csv.replace(/^﻿/, "").trim().split("\r\n");
  const tables = lines.filter((l) => l.startsWith("# tabelle:")).map((l) => l.slice(11));
  assert.deepEqual(tables, ["anlage", "paneele", "tage_paneele", "tage_anlage"]);
  const section = (name) => {
    const i = lines.indexOf(`# tabelle: ${name}`);
    const rest = lines.slice(i + 1);
    const end = rest.findIndex((l) => l.startsWith("# tabelle:"));
    return end < 0 ? rest : rest.slice(0, end);
  };
  // je Tag 8 Sonnenstunden x 5 Paneele; Nachtzeilen ohne Leistung und Temperatur fehlen
  assert.equal(section("paneele").length - 1, 3 * 8 * 5);
  assert.equal(built.panelRows, 120);
  const days = section("tage_anlage");
  assert.equal(days[0], "datum,wr_erzeugung_kwh,tigo_kwh,abweichung,wr_hausverbrauch_kwh,wr_netzbezug_kwh,wr_einspeisung_kwh,wr_fehler_min");
  const first = days[1].split(",");
  assert.equal(first[0], "2026-11-16");
  assert.notEqual(first[1], "99"); // Zähler des Teiltags werden nicht benutzt
  assert.equal(first[4], "");
  const second = days[2].split(",");
  assert.deepEqual([second[1], second[4], second[7]], ["10.5", "20", "12"]);
  assert.equal(section("tage_paneele").length - 1, 3 * 5);
  assert.ok(lines.some((l) => l === "# einstellung.zuordnung: A=MPPT 1"));
});

// Zeitleiste unter „Paneele jetzt“: 48 Stunden im 5-Minuten-Raster bis jetzt, wie im Panel
const STEP = 300e3;
const at = (text) => new Date(`${text}+01:00`).getTime();
const clock = (ms) => new Date(ms).toTimeString().slice(0, 5);
/** Leistung der Anlage: hell zwischen from und to (Uhrzeit in Stunden), je Tag; sonst 4 W Standby. */
function day48(now, light) {
  const t1 = Math.ceil(now / STEP) * STEP;
  const t0 = t1 - 48 * HOUR;
  const vals = [];
  for (let t = t0; t < t1; t += STEP) {
    const d = new Date(t);
    const hour = d.getHours() + d.getMinutes() / 60;
    const [from, to] = light(d) || [99, 0];
    vals.push(hour >= from && hour < to ? 1500 : 4);
  }
  return { t0, vals };
}

test("pvDayWindow: heute mit Licht, Fenster zu vollen Stunden und so lang wie gestern", () => {
  const now = at("2026-11-20T13:20:00");
  const { t0, vals } = day48(now, (d) => (d.getDate() === 19 ? [7 + 50 / 60, 16 + 35 / 60] : [8 + 10 / 60, 24]));
  const win = m.pvDayWindow(vals, t0, STEP, now);
  assert.equal(win.day, "today");
  assert.equal(win.from, at("2026-11-20T07:00:00"));
  assert.equal(win.to, at("2026-11-20T17:00:00"));
  assert.equal(t0 + win.i0 * STEP, win.from);
  assert.equal(win.last, vals.length - 1);
  assert.equal(clock(t0 + win.last * STEP), "13:15");
});

test("pvDayWindow: vor dem ersten Licht der Tag davor; Standby zählt nicht", () => {
  const now = at("2026-11-20T06:25:00");
  const { t0, vals } = day48(now, (d) => (d.getDate() === 19 ? [7 + 50 / 60, 16 + 35 / 60] : null));
  const win = m.pvDayWindow(vals, t0, STEP, now);
  assert.equal(win.day, "yesterday");
  assert.equal(win.from, at("2026-11-19T07:00:00"));
  assert.equal(win.to, at("2026-11-19T17:00:00"));
  assert.equal(clock(t0 + win.last * STEP), "16:55");
  assert.equal(m.pvDayWindow(vals.map(() => 4), t0, STEP, now), null);
  assert.equal(m.pvDayWindow(vals.map(() => null), t0, STEP, now), null);
  assert.equal(m.pvDayWindow(null, t0, STEP, now), null);
});

test("pvDayWindow: am Tag der Zeitumstellung zählt die Uhrzeit", () => {
  const now = new Date("2026-10-25T12:00:00+01:00").getTime(); // in der Nacht von 3 auf 2 Uhr zurückgestellt
  const { t0, vals } = day48(now, (d) => (d.getDate() === 24 ? [8, 18] : [8 + 10 / 60, 24]));
  const win = m.pvDayWindow(vals, t0, STEP, now);
  assert.equal(clock(win.from), "08:00");
  assert.equal(clock(win.to), "18:00");
  assert.equal(win.to - win.from, 10 * HOUR);
});

test("pvDayIndex: Stelle auf der Zeitleiste zum Raster, begrenzt auf die Werte", () => {
  const now = at("2026-11-20T13:20:00");
  const { t0, vals } = day48(now, (d) => (d.getDate() === 19 ? [7 + 50 / 60, 16 + 35 / 60] : [8 + 10 / 60, 24]));
  const win = m.pvDayWindow(vals, t0, STEP, now);
  assert.equal(m.pvDayIndex(win, t0, STEP, 0), win.i0);
  assert.equal(m.pvDayIndex(win, t0, STEP, -0.2), win.i0);
  assert.equal(clock(t0 + m.pvDayIndex(win, t0, STEP, 0.5) * STEP), "12:00");
  assert.equal(clock(t0 + m.pvDayIndex(win, t0, STEP, 0.52) * STEP), "12:10");
  // nach jetzt gibt es noch nichts: der letzte Wert
  assert.equal(m.pvDayIndex(win, t0, STEP, 0.9), win.last);
  assert.equal(m.pvDayIndex(win, t0, STEP, 1.5), win.last);
});

test("pvEnergy: Leistung im 5-Minuten-Raster zu kWh, Lücken zählen nicht", () => {
  near(m.pvEnergy(new Array(12).fill(1200), 0, 11, STEP), 1.2);
  near(m.pvEnergy([1200, null, 1200, 1200], 0, 3, STEP), 0.3);
  near(m.pvEnergy([1200, 1200, 1200], 1, 1, STEP), 0.1);
  near(m.pvEnergy([1200, 1200], 0, 9, STEP), 0.2);
});

test("pvTileReading zeigt auf den Kacheln Leistung, Spannung oder Strom", () => {
  const p = { power: 287.4, vin: 34.56, current: 8.31 };
  assert.deepEqual(m.pvTileReading(p), { value: 287.4, text: "287", unit: "W" });
  assert.deepEqual(m.pvTileReading(p, "voltage_in"), { value: 34.56, text: "34,6", unit: "V" });
  assert.deepEqual(m.pvTileReading(p, "current"), { value: 8.31, text: "8,3", unit: "A" });
  assert.deepEqual(m.pvTileReading({ power: 0, vin: null }, "voltage_in"), { value: null, text: "–", unit: "V" });
  assert.deepEqual(m.PV_TILE_METRICS.map((x) => x.label), ["W", "V", "A"]);
});

test("tabFromQuery: Reiter aus der Adresse, auch mit deutschem Namen", () => {
  assert.equal(m.tabFromQuery("?tab=history"), "history");
  assert.equal(m.tabFromQuery("?tab=Vergleich"), "compare");
  assert.equal(m.tabFromQuery("?tab=auswertung"), "analysis");
  assert.equal(m.tabFromQuery("?tab=pv"), null);
  assert.equal(m.tabFromQuery(""), null);
});

test("Reiterleiste: fünf Reiter, jeder mit eigenem Symbol", () => {
  assert.deepEqual(m.TABS.map(([key]) => key), ["now", "history", "compare", "analysis", "money"]);
  const icons = m.TABS.map(([key]) => m.navIcon(key));
  assert.ok(icons.every((svg) => svg.startsWith("<svg")));
  assert.equal(new Set(icons).size, 5);
});

test("shiftDay und dayNav: Tage über die Zeitumstellung, Grenzen heute und erster Tag", () => {
  const at = (iso) => new Date(iso).getTime();
  const autumn = at("2026-10-25T00:00:00+02:00");
  assert.equal(m.shiftDay(autumn, 1) - autumn, 25 * HOUR);
  const now = at("2026-11-20T09:15:00+01:00");
  const today = m.dayNav(null, null, now);
  assert.equal(today.today, true);
  assert.equal(today.next, false);
  const first = m.dayNav(at("2026-11-18T00:00:00+01:00"), at("2026-11-18T00:00:00+01:00"), now);
  assert.equal(first.prev, false);
  assert.equal(first.next, true);
});

test("Ertrag: Euro, Monat und Abstand deutsch", () => {
  assert.equal(m.fmtEuro(1234.5), "1.235 €");
  assert.equal(m.fmtEuro(12.3), "12,30 €");
  assert.equal(m.fmtMonat("2033-05-14"), "Mai 2033");
  const now = new Date("2026-12-20T09:00:00+01:00").getTime();
  assert.equal(m.bisText("2033-05-14", now), "in 6 Jahren und 5 Monaten");
  assert.equal(m.bisText("2027-12-01", now), "in einem Jahr");
  assert.equal(m.bisText("2027-01-01", now), "in 1 Monat");
});

test("Ertrag: Kurve ab Startwert und Summen je Jahr", () => {
  const monate = [
    { monat: "2025-11", euro: 10, erzeugung_kwh: 100, eigenverbrauch_kwh: 60, einspeisung_kwh: 40, bezug_kwh: 140 },
    { monat: "2025-12", euro: 5, erzeugung_kwh: 50, eigenverbrauch_kwh: 30, einspeisung_kwh: 20, bezug_kwh: 170 },
    { monat: "2026-01", euro: 7.5, erzeugung_kwh: 70, eigenverbrauch_kwh: 50, einspeisung_kwh: 20, bezug_kwh: null },
  ];
  assert.deepEqual(m.ertragKurve(monate, 100).map((k) => k.kum), [110, 115, 122.5]);
  const [j25, j26] = m.ertragJahre(monate);
  assert.equal(j25.erzeugung, 150);
  assert.equal(j25.quote, 60);
  assert.equal(j25.autarkie, 22.5); // 90 ÷ (90 + 310)
  assert.equal(j26.autarkie, null); // Bezug fehlt
  assert.equal(m.monatIndex("2026-01") - m.monatIndex("2025-11"), 2);
  assert.equal(m.tabFromQuery("?tab=ertrag"), "money");
});

test("Ertrag: Summen, je kWp und Vorjahresmonate", () => {
  const monate = [
    { monat: "2025-06", euro: 100, erzeugung_kwh: 1200, eigenverbrauch_kwh: 600, einspeisung_kwh: 600, bezug_kwh: 100, ohne_pv_euro: 210, mit_pv_euro: -18, akku_euro: 12, wallbox_kwh: 200, wallbox_solar_kwh: 150, wallbox_solar_euro: 45 },
    { monat: "2026-05", euro: 90, erzeugung_kwh: 1000, eigenverbrauch_kwh: 500, einspeisung_kwh: 500, bezug_kwh: null, ohne_pv_euro: null, mit_pv_euro: null, akku_euro: 10, wallbox_kwh: 100, wallbox_solar_kwh: 50, wallbox_solar_euro: 15 },
    { monat: "2026-06", euro: 110, erzeugung_kwh: 1320, eigenverbrauch_kwh: 700, einspeisung_kwh: 620, bezug_kwh: 90 },
  ];
  const z = m.ertragSumme(monate);
  assert.equal(z.akku_euro, 22);
  assert.equal(z.ohne_pv_euro, 210);
  assert.equal(z.voll.ohne_pv_euro, false);
  assert.equal(z.wallbox_solar_kwh, 200);
  const [j25, j26] = m.ertragJahre(monate, 10);
  assert.equal(j25.jeKwp, 120);
  assert.equal(j26.jeKwp, 232);
  assert.equal(j26.autarkie, null);
  const reihe = m.vorjahrMonate(monate, 2);
  assert.deepEqual(reihe, [{ monat: "2026-05", kwh: 1000, vorjahr: null }, { monat: "2026-06", kwh: 1320, vorjahr: 1200 }]);
  assert.equal(m.prozentDiff(1320, 1200), 10);
  assert.equal(m.prozentDiff(5, null), null);
});

test("herkunftZeilen nennt das Gerät und warum ein Zähler nicht gilt", () => {
  const rows = m.herkunftZeilen([
    { menge: "erzeugung", quelle: "wechselrichter", entity: "sensor.a", ersatz: false, grund: null },
    { menge: "netzbezug", quelle: "zaehler", entity: "sensor.netz", ersatz: false, grund: null },
    { menge: "einspeisung", quelle: "wechselrichter", entity: "sensor.b", ersatz: true, gewaehlt: "sensor.alt", grund: "fehlt" },
    { menge: "wallbox", quelle: "zaehler", entity: "sensor.go_e", ersatz: false, grund: null },
  ]);
  assert.deepEqual(rows.map((z) => z.quelle), ["Wechselrichter", "Netzzähler", "Wechselrichter (Ersatz)", "eigener Zähler"]);
  assert.equal(rows[2].warn, "sensor.alt gibt es nicht, vermutlich umbenannt.");
  assert.deepEqual(m.herkunftZeilen(undefined), []);
  assert.equal(m.quelleVon([{ menge: "netzbezug", quelle: "zaehler" }], "netzbezug"), "Netzzähler");
});

test("tagesBilanz: Verbrauch aus Erzeugung, Einspeisung und Bezug", () => {
  assert.deepEqual(m.tagesBilanz({ pv: 10, exp: 4, imp: 2, load: 99 }), { selfUse: 0.6, use: 8, whole: true });
  assert.deepEqual(m.tagesBilanz({ pv: 0, exp: 0, imp: 5, load: 4 }), { selfUse: null, use: 5, whole: true });
  assert.deepEqual(m.tagesBilanz({ pv: 10, exp: null, imp: 2, load: 7 }), { selfUse: null, use: 7, whole: false });
  assert.deepEqual(m.tagesBilanz({}), { selfUse: null, use: null, whole: false });
});

test("Ablesung: ein Tipp zeigt sie, sie bleibt stehen, der zweite Tipp schließt", () => {
  const log = [];
  const host = { getBoundingClientRect: () => ({ left: 0, top: 0 }) };
  m.bindReadout(host, {
    g: { n: 10, t0: 0, step: 1 }, at: (px) => Math.floor(px / 30), x: (i) => (i + 0.5) * 30,
    show: (i) => { log.push(i); }, hide: () => { log.push("zu"); },
  });
  const tap = (x) => ["pointerdown", "pointerup", "pointerleave"].forEach((type) =>
    host[`on${type}`]({ clientX: x, clientY: 10, pointerType: "touch" }));
  tap(100);
  assert.deepEqual(log, [3]);
  tap(100);
  assert.deepEqual(log, [3, "zu"]);
});

test("hausWerte: Verbrauch aus Dach, Netz, Akku und Wallbox", () => {
  const tag = m.hausWerte({ pv: 3420, netz: -480, akku: -900, soc: 82, wallbox: 1400 });
  assert.equal(tag.haus.w, 640);
  assert.deepEqual([tag.haus.wert, tag.haus.text], ["640 W", "verbraucht"]);
  assert.deepEqual([tag.netz.wert, tag.netz.text], ["480 W", "eingespeist"]);
  assert.deepEqual([tag.akku.wert, tag.akku.text], ["82 %", "lädt 900 W"]);
  assert.deepEqual([tag.auto.wert, tag.auto.text], ["1,4 kW", "lädt"]);

  const nacht = m.hausWerte({ pv: 0, netz: 4, akku: 380, soc: 54, wallbox: 3 });
  assert.equal(nacht.netz.text, "kein Bezug");
  assert.equal(nacht.netz.wert, "0 W");
  assert.equal(nacht.akku.text, "gibt 380 W ab");
  assert.deepEqual([nacht.auto.wert, nacht.auto.text, nacht.auto.aktiv], ["Aus", "lädt nicht", false]);
  assert.equal(nacht.haus.w, 381);
});

test("hausWerte: nicht Gewähltes fehlt, ein ausgefallener Sensor macht das Haus unbekannt", () => {
  assert.deepEqual(m.hausWerte({ pv: 500 }), {});
  assert.deepEqual(Object.keys(m.hausWerte({ pv: 500, soc: 40 })), ["akku"]);
  assert.equal(m.hausWerte({ pv: 500, soc: 40 }).akku.text, "geladen");
  assert.equal(m.hausWerte({ pv: 500, netz: 100 }).haus.w, 600);
  const aus = m.hausWerte({ pv: 500, netz: 100, akku: null, soc: null, wallbox: null });
  assert.deepEqual([aus.haus.wert, aus.haus.text], ["–", "kein Wert"]);
  assert.deepEqual([aus.akku.wert, aus.akku.text], ["–", "kein Wert"]);
  assert.deepEqual([aus.auto.wert, aus.auto.text], ["–", "kein Wert"]);
});

test("hausZeit und hausZahl", () => {
  assert.equal(m.hausZeit(0, "below_horizon"), "nacht");
  assert.equal(m.hausZeit(null, "below_horizon"), "nacht");
  assert.equal(m.hausZeit(120, "below_horizon"), "tag");
  assert.equal(m.hausZeit(0, "above_horizon"), "tag");
  assert.equal(m.hausZeit(0, undefined), "tag");
  assert.deepEqual(m.hausZahl(3420), ["3,42", "kW"]);
  assert.deepEqual(m.hausZahl(640), ["640", "W"]);
  assert.deepEqual(m.hausZahl(12), ["0", "W"]);
  assert.deepEqual(m.hausZahl(null), ["–", "kW"]);
});

test("pvFlaechen und pvMediane: die Nordseite wird nur mit sich verglichen", () => {
  const nord = { name: "Nordseite", paneele: ["A3", "A4"] };
  const g = m.pvFlaechen(["A1", "A2", "A3", "A4"], nord);
  assert.deepEqual(g, [{ name: null, panels: ["A1", "A2"] }, { name: "Nordseite", panels: ["A3", "A4"] }]);
  const med = m.pvMediane(g, (l) => ({ A1: 200, A2: 220, A3: 60, A4: null })[l]);
  assert.deepEqual([...med], [["A1", 210], ["A2", 210], ["A3", 60], ["A4", 60]]);
  assert.deepEqual(m.pvFlaechen(["A1"], { name: "Nordseite", paneele: [] }), [{ name: null, panels: ["A1"] }]);
});

test("pvAnalysis und pvFindings: Nordseite ohne falsche Befunde, echte Schwäche dort bleibt sichtbar", () => {
  const sc = scenario();
  const nord = (label, k) => ({ ...sc.panels[0], label, power: sc.panels[0].power.map((v) => v * k), powerMin: sc.panels[0].powerMin.map((v) => v * k) });
  sc.panels = [sc.panels[0], sc.panels[4], { ...sc.panels[4], label: "A6" }, nord("N1", 0.3), nord("N2", 0.3), nord("N3", 0.15)];
  const labels = sc.panels.map((p) => p.label);
  sc.strings[0].panels = labels;
  const warn = () => m.pvFindings(m.pvAnalysis(sc)).filter((f) => f.title.startsWith("Paneel "));
  assert.deepEqual(warn().map((f) => f.title.split(" ")[1]).sort(), ["N1", "N2", "N3"]);
  sc.strings[0].flaechen = m.pvFlaechen(labels, { name: "Nordseite", paneele: ["N1", "N2", "N3"] });
  assert.deepEqual(warn().map((f) => f.title), ["Paneel N3 liefert dauerhaft weniger"]);
  assert.match(warn()[0].text, /50 % des Medians der Fläche Nordseite/);
  // der Abgleich mit dem MPPT bleibt je String
  assert.equal(m.pvAnalysis(sc).strings.length, 1);
  assert.equal(m.pvAnalysis(sc).strings[0].panels, 6);
});

test("entitaetenIn: sammelt Entitäts-IDs, damit fremde Änderungen nichts neu zeichnen", () => {
  const ids = m.entitaetenIn(
    { version: "0.5.1", entities: { ent_pv_power: "sensor.pv" }, hausbild: { an: true, entitaeten: { netz: "sensor.netz_leistung" } } },
    { panels: [{ label: "A1", entities: { power: "sensor.panel_a1_power" } }], grid: { A1: [0, 2] } }, null);
  assert.deepEqual([...ids], ["sensor.pv", "sensor.netz_leistung", "sensor.panel_a1_power"]);
});

test("Kopf: reicht unter die Statusleiste, Tagesauswahl bleibt beim Scrollen darunter", () => {
  const css = m.STYLE;
  const kopf = css.match(/^\.bar \{[^}]*\}/m)[0];
  assert.match(kopf, /--oben: var\(--safe-area-inset-top, 0px\)/);
  assert.match(kopf, /margin-top: calc\(-1 \* var\(--oben\)\)/);
  // jede Regel, die den Innenabstand des Kopfes setzt, muss den Rand mitnehmen
  const abstaende = [...css.matchAll(/^\s*\.bar \{[^}]*padding: ([^;]*);/gm)].map((t) => t[1]);
  assert.equal(abstaende.length, 2);
  for (const a of abstaende) assert.match(a, /var\(--oben\)/);
});
