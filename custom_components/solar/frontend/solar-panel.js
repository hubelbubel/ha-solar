/*
 * Solar – Panel für die Seitenleiste von Home Assistant.
 * Reines JavaScript ohne Build-Schritt und ohne externe Abhängigkeiten, Design „Anthrazit & Gold“.
 *
 * Reiter (schwebende Leiste unten):
 *   Jetzt      – was das Dach liefert, Kacheln je Optimierer (W/V/A, anordenbar wie auf dem Dach), Zeitleiste, Kennwerte
 *   Verlauf    – Anlage (Wechselrichter gegen Optimierer, Spannung, Strom) oder einzelne Paneele, 24 h bis 7 Tage
 *   Vergleich  – Wechselrichter und Optimierer je String, Ertrag je Paneel
 *   Auswertung – die letzten 7 Tage und Export
 * Oben im Kopf der gezeigte Tag: Tageswerte und Verläufe folgen ihm, Live-Werte bleiben live.
 *
 * Die Rechenfunktionen stammen aus dem Energy Hub (bis 0.9) und sind hier mit Node getestet (tests/panel.test.mjs).
 */

const DOMAIN = "solar";
const SVG_NS = "http://www.w3.org/2000/svg";
// Paneele, die im Verlauf gleichzeitig farbig hervorgehoben werden können (Farben --p1 bis --p7)
const PANEL_SLOTS = 7;
const PV_INVERTER_KEYS = [
  "ent_inv_status", "ent_mppt1_power", "ent_mppt1_voltage", "ent_mppt1_current", "ent_mppt2_power",
  "ent_mppt2_voltage", "ent_mppt2_current", "ent_grid_frequency", "ent_pv_energy_today", "ent_pv_energy_total",
  "ent_load_energy_today", "ent_load_energy_total", "ent_import_energy_today", "ent_import_energy_total",
  "ent_export_energy_today", "ent_export_energy_total",
];
// Sensoren, deren Langzeitstatistik den ersten Tag mit Daten liefert
const FIRST_DAY_KEYS = ["ent_pv_power", "ent_mppt1_power", "ent_pv_energy_total", "ent_mppt2_power"];
const GAP_STATES = new Set(["unknown", "unavailable", "none", ""]);
export const isGap = (raw) => raw === null || raw === undefined || GAP_STATES.has(String(raw).toLowerCase());

/* ---------------------------------------------------------------- Helfer */

const nf0 = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const tfTime = new Intl.DateTimeFormat("de-DE", { hour: "2-digit", minute: "2-digit" });
const tfShortDay = new Intl.DateTimeFormat("de-DE", { weekday: "short", day: "2-digit", month: "2-digit" });

const isNum = (v) => typeof v === "number" && Number.isFinite(v);
const fmtW = (v) => (isNum(v) ? `${nf0.format(v)} W` : "–");
export const fmtKw = (v) => (!isNum(v) ? "–" : Math.abs(v) < 1000 ? `${nf0.format(v)} W` : `${nf1.format(v / 1000)} kW`);
const fmtKwh = (v) => (isNum(v) ? `${nf1.format(v)} kWh` : "–");
const fmtC = (v) => (isNum(v) ? `${nf1.format(v)} °C` : "–");
const cap = (text) => text.charAt(0).toUpperCase() + text.slice(1);
// aus „am 17. November“ wird „17. November“, aus „heute“ wird „Heute“
export const nameOf = (word) => (word.startsWith("am ") ? word.slice(3) : cap(word));
const PV_METRICS = [
  { key: "power", label: "Leistung", unit: "Watt", fmt: (v) => fmtW(v) },
  { key: "voltage_in", label: "Spannung", unit: "Volt", fmt: (v) => (isNum(v) ? `${nf1.format(v)} V` : "–") },
  { key: "current", label: "Strom", unit: "Ampere", fmt: (v) => (isNum(v) ? `${new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v)} A` : "–") },
  { key: "temperature", label: "Temperatur", unit: "°C", fmt: (v) => fmtC(v) },
];

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return el;
}

function s(tag, attrs, ...children) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v !== null && v !== undefined) el.setAttribute(k, v);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined) continue;
    el.append(child.nodeType ? child : document.createTextNode(String(child)));
  }
  return el;
}

/** Erstes Raster der Ansicht „24 Stunden“: heute die letzten 24 Stunden, ein früherer Tag ab Mitternacht. */
const dayFrom = (set) => Math.max(0, set.day === null
  ? set.n - Math.round(86400e3 / set.step) : Math.round((set.day - set.t0) / set.step));

/** Gruppe von Umschaltern; genau einer ist gedrückt. items: [[Wert, Text]] */
export function segmented(label, items, selected, onPick) {
  const group = h("div", { class: "seg", role: "group", "aria-label": label });
  for (const [value, text] of items) {
    group.append(h("button", {
      "aria-pressed": String(value === selected),
      onclick: (e) => {
        for (const b of group.children) b.setAttribute("aria-pressed", String(b === e.currentTarget));
        onPick(value);
      },
    }, text));
  }
  return group;
}

function niceTicks(min, max, count = 4) {
  if (!(max > min)) return [min];
  const raw = (max - min) / count;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * pow).find((st) => st >= raw) || raw;
  const ticks = [];
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-6; v += step) {
    ticks.push(Math.round(v * 1e6) / 1e6);
  }
  return ticks;
}

/* ------------------------------------------------------------------ Tage */

/** Mitternacht (Ortszeit) des Tages, in den ms fällt. */
export function midnightOf(ms) {
  const d = new Date(ms);
  d.setHours(0, 0, 0, 0);
  return d.getTime();
}

/** Mitternacht k Tage nach dem Tag von day (k < 0: davor). Tage mit Zeitumstellung haben 23 oder 25 Stunden. */
export function shiftDay(day, k) {
  const d = new Date(midnightOf(day));
  d.setDate(d.getDate() + k);
  return d.getTime();
}

/**
 * Zeitfenster für Verläufe und Tageswerte. day: Mitternacht des gewählten Tages, null für heute.
 * Heute endet das Fenster jetzt (auf das Raster aufgerundet) und reicht hours zurück.
 * Ein früherer Tag endet um Mitternacht danach und umfasst hours / 24 ganze Kalendertage.
 * Liefert { t0, t1, n } mit n Rastern der Breite step.
 */
export function dayWindow(day, hours, step, now) {
  if (day === null) {
    const t1 = Math.ceil(now / step) * step;
    return { t0: t1 - hours * 3600e3, t1, n: Math.round((hours * 3600e3) / step) };
  }
  const t1 = shiftDay(day, 1);
  const t0 = shiftDay(day, 1 - Math.max(1, Math.round(hours / 24)));
  return { t0, t1, n: Math.round((t1 - t0) / step) };
}

/** „heute“, „gestern“ oder „am 17. November“ (kurz „am 17.11.“); in einem anderen Jahr mit Jahreszahl. */
export function dayWord(day, now, short = false) {
  const k = Math.round((midnightOf(now) - midnightOf(day)) / 86400e3);
  if (k === 0) return "heute";
  if (k === 1) return "gestern";
  const d = new Date(day);
  const opts = short ? { day: "numeric", month: "numeric" } : { day: "numeric", month: "long" };
  if (d.getFullYear() !== new Date(now).getFullYear()) opts.year = "numeric";
  return `am ${new Intl.DateTimeFormat("de-DE", opts).format(d)}`;
}

/**
 * Zustand der Tagesleiste. day: Mitternacht des gewählten Tages, null für heute.
 * first: Mitternacht des ersten Tages mit Daten, null solange unbekannt.
 * Zurück geht es bis zum ersten Tag, vor bis heute.
 */
export function dayNav(day, first, now) {
  const today = midnightOf(now);
  const d = day === null ? today : Math.min(midnightOf(day), today);
  const k = Math.round((today - d) / 86400e3);
  const date = new Date(d);
  const opts = { weekday: "long", day: "numeric", month: "long" };
  if (date.getFullYear() !== new Date(now).getFullYear()) opts.year = "numeric";
  return {
    label: new Intl.DateTimeFormat("de-DE", opts).format(date),
    rel: k === 0 ? "Heute" : k === 1 ? "Gestern" : `vor ${k} Tagen`,
    today: k === 0,
    prev: first === null || d > midnightOf(first),
    next: k > 0,
  };
}

/* ---------------------------------------------------------------- Export */

/**
 * Zeitgewichteter Mittelwert je Raster. Home Assistant speichert nur Änderungen,
 * deshalb gilt ein Wert so lange, bis der nächste kommt. Zeiten ohne gültigen
 * Wert (unbekannt, nicht verfügbar) zählen nicht mit.
 * rows: [[Millisekunden, Rohzustand]] aufsteigend; tEnd: bis wann Daten vorliegen.
 */
export function stepSeries(rows, t0, step, n, tEnd, toNumber = Number) {
  const out = new Array(n).fill(null);
  const read = (raw) => {
    if (isGap(raw)) return null;
    const v = toNumber(raw);
    return Number.isFinite(v) ? v : null;
  };
  let i = 0;
  let value = null;
  while (i < rows.length && rows[i][0] <= t0) value = read(rows[i++][1]);
  for (let b = 0; b < n; b++) {
    const start = t0 + b * step;
    const end = Math.min(start + step, tEnd);
    if (end <= start) break;
    let cursor = start;
    let area = 0;
    let covered = 0;
    while (i < rows.length && rows[i][0] < end) {
      const t = rows[i][0];
      if (value !== null) {
        area += value * (t - cursor);
        covered += t - cursor;
      }
      cursor = t;
      value = read(rows[i++][1]);
    }
    if (value !== null) {
      area += value * (end - cursor);
      covered += end - cursor;
    }
    if (covered > 0) out[b] = area / covered;
  }
  return out;
}

/** Textzustand am Ende jedes Rasters. */
export function stepText(rows, t0, step, n, tEnd) {
  const out = new Array(n).fill(null);
  let i = 0;
  let value = null;
  for (let b = 0; b < n; b++) {
    const start = t0 + b * step;
    if (start >= tEnd) break;
    const end = Math.min(start + step, tEnd);
    while (i < rows.length && rows[i][0] <= end) {
      const raw = rows[i++][1];
      value = isGap(raw) ? null : String(raw);
    }
    out[b] = value;
  }
  return out;
}

/** Für Ein/Aus-Zustände: Anteil der Zeit "on" (0 bis 1) und Einschaltvorgänge je Raster. */
export function stepBinary(rows, t0, step, n, tEnd) {
  const share = stepSeries(rows, t0, step, n, tEnd, (raw) => (raw === "on" ? 1 : raw === "off" ? 0 : NaN));
  const starts = share.map((v) => (v === null ? null : 0));
  let prev = null;
  for (const [t, raw] of rows) {
    if (raw === "on" && prev === "off" && t > t0) {
      const b = Math.floor((t - t0) / step);
      if (b < n && starts[b] !== null) starts[b] += 1;
    }
    if (raw === "on" || raw === "off") prev = raw;
  }
  return { share, starts };
}

/**
 * Zeitabschnitte, in denen ein Zustand aktiv ist, beschnitten auf t0 bis tEnd.
 * began = der Abschnitt hat innerhalb des Zeitraums begonnen; open = er läuft bei tEnd noch.
 * Kurze Ausfälle des Sensors (nicht verfügbar) trennen einen Abschnitt nicht.
 */
export function episodes(rows, isActive, t0, tEnd) {
  const out = [];
  let start = null;
  for (const [t, raw] of rows) {
    if (isGap(raw) || t >= tEnd) continue;
    const active = Boolean(isActive(raw));
    if (active && start === null) start = t;
    else if (!active && start !== null) {
      if (t > t0) out.push({ start: Math.max(start, t0), end: t, began: start > t0, open: false });
      start = null;
    }
  }
  if (start !== null) out.push({ start: Math.max(start, t0), end: tEnd, began: start > t0, open: true });
  return out;
}

/** Ortszeit mit Zeitzonenversatz, z. B. 2026-11-16T12:05:00+01:00. */
export function isoLocal(ms) {
  const d = new Date(ms);
  const p = (v, l = 2) => String(v).padStart(l, "0");
  const off = -d.getTimezoneOffset();
  const sign = off < 0 ? "-" : "+";
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
    + `${sign}${p(Math.floor(Math.abs(off) / 60))}:${p(Math.abs(off) % 60)}`;
}

export function csvCell(v) {
  if (v === null || v === undefined) return "";
  if (typeof v === "number") return Number.isFinite(v) ? String(Math.round(v * 1000) / 1000) : "";
  const text = String(v);
  return /[",\r\n]/.test(text) || text !== text.trim() ? `"${text.replaceAll('"', '""')}"` : text;
}

const clamp01 = (v) => Math.min(1, Math.max(0, v));
const fmtPct = (v) => (isNum(v) ? `${nf0.format(v * 100)} %` : "–");
const fmtDur = (min) => (min >= 60 ? `${Math.floor(min / 60)} h ${Math.round(min % 60)} min` : `${Math.round(min)} min`);

/** Erstes und letztes Raster, das eine Zeile ab t mit der Dauer dur überdeckt. */
function rowSpan(t, dur, t0, step) {
  const a = Math.floor((t - t0) / step);
  return [a, dur > step ? Math.ceil((t + dur - t0) / step) - 1 : a];
}

/**
 * Verteilt Statistik-Zeilen [[Startzeit, Mittelwert, Dauer?]] auf ein festes Raster.
 * Ist eine Zeile länger als das Raster (ein Stundenwert im 5-Minuten-Raster), gilt sie in jedem Raster, das sie überdeckt.
 */
export function rowsToGrid(rows, t0, step, n) {
  const sum = new Array(n).fill(0);
  const cnt = new Array(n).fill(0);
  for (const [t, v, dur = 0] of rows) {
    if (!isNum(v)) continue;
    const [a, z] = rowSpan(t, dur, t0, step);
    for (let b = Math.max(0, a); b <= Math.min(n - 1, z); b++) {
      sum[b] += v;
      cnt[b] += 1;
    }
  }
  return sum.map((total, b) => (cnt[b] ? total / cnt[b] : null));
}

/**
 * Zunahme eines Zählers je Raster als mittlere Leistung in Watt.
 * rows: [[Beginn ms, Zunahme, Dauer?]] aus der Statistik (Typ "change"); factor rechnet in kWh um.
 * Die Zunahme einer längeren Zeile verteilt sich gleichmäßig auf die überdeckten Raster.
 */

/* -------------------------------------------------------------------- PV */

export const INVERTER_STATUS = {
  0: "Wartet", 1: "Prüft", 2: "Am Netz", 3: "Notstrom", 4: "Behebbarer Fehler",
  5: "Dauerhafter Fehler", 6: "Update", 7: "Selbstladung",
};

/** Status des Wechselrichters als Text; Codes 0 bis 7 werden übersetzt. fault = Fehlerzustand. */
export function inverterStatus(raw) {
  if (isGap(raw)) return null;
  const text = String(raw).trim();
  const code = /^\d+(\.0+)?$/.test(text) ? Number(text) : null;
  if (code !== null) {
    const name = INVERTER_STATUS[code];
    return { code, text: name ?? `Code ${code}`, fault: code === 4 || code === 5, ok: code === 2 };
  }
  return { code: null, text, fault: /fehler|fault|error|störung/i.test(text), ok: /netz|grid|normal/i.test(text) };
}

export function median(values) {
  const v = values.filter(isNum).sort((a, b) => a - b);
  if (!v.length) return null;
  const m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}

/**
 * Vergleichsgruppen eines Strings: seine Paneele auf der Hauptfläche und die auf der zweiten Dachfläche.
 * flaeche: { name, paneele } aus den Optionen; der Name der Hauptfläche ist null.
 */
export function pvFlaechen(labels, flaeche = null) {
  const zweite = new Set(flaeche?.paneele || []);
  return [
    { name: null, panels: labels.filter((l) => !zweite.has(l)) },
    { name: flaeche?.name || "Zweite Fläche", panels: labels.filter((l) => zweite.has(l)) },
  ].filter((g) => g.panels.length);
}

/** Vergleichswert je Paneel: Label -> Median seiner Gruppe. value(label) liefert den Wert eines Paneels. */
export function pvMediane(flaechen, value) {
  const out = new Map();
  for (const g of flaechen) {
    const med = median(g.panels.map(value));
    for (const label of g.panels) out.set(label, med);
  }
  return out;
}

/**
 * Tigo-Strings mit ihren Paneelen und dem MPPT, an dem sie hängen.
 * Zuordnung aus den Einstellungen (tigo_string_mppt1/2); ohne sie: ein einziger String
 * gehört zu MPPT 1, zwei Strings bei zwei MPPTs in ihrer Reihenfolge.
 */
export function pvStrings(layout, settings = {}, entities = {}, flaeche = null) {
  const panels = layout?.panels || [];
  const names = [];
  for (const s of layout?.strings || []) if (!names.includes(s.name)) names.push(s.name);
  for (const p of panels) if (p.string && !names.includes(p.string)) names.push(p.string);
  const out = names.map((name) => ({ name, panels: panels.filter((p) => p.string === name).map((p) => p.label), mppt: null }));
  const loose = panels.filter((p) => !p.string).map((p) => p.label);
  if (loose.length) out.push({ name: null, panels: loose, mppt: null });
  const has = (k) => Boolean(entities[`ent_mppt${k}_power`] || (entities[`ent_mppt${k}_voltage`] && entities[`ent_mppt${k}_current`]));
  const wanted = [1, 2].map((k) => String(settings[`tigo_string_mppt${k}`] ?? "").trim().toLowerCase());
  if (wanted.some(Boolean)) {
    for (const s of out) {
      const k = wanted.indexOf(String(s.name ?? "").toLowerCase());
      if (s.name !== null && k >= 0) s.mppt = k + 1;
    }
  } else {
    const named = out.filter((s) => s.name !== null && s.panels.length);
    const all = out.filter((s) => s.panels.length);
    if (all.length === 1 && has(1)) all[0].mppt = 1;
    else if (named.length === 2 && all.length === 2 && has(1) && has(2)) [named[0].mppt, named[1].mppt] = [1, 2];
  }
  return out.filter((s) => s.panels.length).map((s) => ({ ...s, flaechen: pvFlaechen(s.panels, flaeche) }));
}

/** So viele Kacheln stehen in einer Zeile, solange noch nichts angeordnet ist. */
export const PV_GRID_COLS = 8;

/**
 * Platz jedes Optimierers im Raster „Paneele jetzt“ als [Zeile, Spalte], beides ab 0.
 * groups: Labels je String. saved: gespeicherte Plätze {Label: [Zeile, Spalte]}.
 * Gespeicherte Plätze bleiben, Labels, die es nicht mehr gibt, fallen weg. Neue Optimierer und
 * solche auf einer schon belegten Zelle kommen unter die Anordnung, jeder String in eine neue Zeile.
 */
export function pvGridPlace(groups, saved = {}, cols = PV_GRID_COLS) {
  const pos = {};
  const taken = new Set();
  const valid = (p) => Array.isArray(p) && p.length === 2 && p.every((x) => Number.isInteger(x) && x >= 0);
  for (const label of groups.flat()) {
    const p = saved && Object.hasOwn(saved, label) ? saved[label] : null;
    if (!valid(p) || taken.has(`${p[0]},${p[1]}`)) continue;
    pos[label] = [p[0], p[1]];
    taken.add(`${p[0]},${p[1]}`);
  }
  let row = Object.values(pos).reduce((max, p) => Math.max(max, p[0] + 1), 0);
  for (const labels of groups) {
    const rest = labels.filter((label) => !Object.hasOwn(pos, label));
    rest.forEach((label, i) => { pos[label] = [row + Math.floor(i / cols), i % cols]; });
    row += Math.ceil(rest.length / cols);
  }
  return pos;
}

/**
 * Setzt ein Paneel auf [Zeile, Spalte]; ist die Zelle belegt, tauschen die beiden die Plätze.
 * -1 ist erlaubt (der freie Rand beim Anordnen). Danach beginnt das Raster wieder bei 0, 0.
 */
export function pvGridMove(pos, label, row, col) {
  const out = Object.fromEntries(Object.entries(pos).map(([l, p]) => [l, [...p]]));
  if (!Object.hasOwn(out, label)) return out;
  const other = Object.keys(out).find((l) => l !== label && out[l][0] === row && out[l][1] === col);
  if (other) out[other] = [...out[label]];
  out[label] = [row, col];
  const cells = Object.values(out);
  const r0 = Math.min(...cells.map((p) => p[0]));
  const c0 = Math.min(...cells.map((p) => p[1]));
  for (const p of cells) {
    p[0] -= r0;
    p[1] -= c0;
  }
  return out;
}

/** Zeile oder Spalte eines CSS-Grids an der Stelle offset (px ab Rasteranfang); sizes: Spuren in px. */
export function gridTrackAt(sizes, gap, offset) {
  let edge = 0;
  for (let i = 0; i < sizes.length; i++) {
    edge += sizes[i];
    if (offset < edge + gap / 2) return i;
    edge += gap;
  }
  return sizes.length - 1;
}

/** Schwellen der PV-Auswertung. Setzungen dieses Projekts, siehe README. */
export const PV_LIMITS = {
  dayMinKwh: 0.15, // Tage, an denen das mittlere Paneel weniger liefert, zählen nicht
  weakRatio: 0.9, // dauerhaft schwächer: unter 90 % des Medians ...
  weakDayShare: 0.6, // ... an mindestens 60 % der Tage
  shadeRatio: 0.8, // zeitweise schwächer: in einzelnen Stunden unter 80 %
  shadeHourShare: 0.15, // nur Stunden mit mindestens 15 % der stärksten Stunde
  evenRatio: 0.95, // gleichmäßig: alle Paneele mindestens 95 %
  dropoutW: 1, // Paneel auf 0 W ...
  dropoutOthersW: 20, // ... während die anderen im String mindestens 20 W lieferten
  dropoutMinHours: 2,
  hotC: 75,
  matchDev: 0.06, // Optimierer und Wechselrichter stimmen überein bis 6 %
  lossDev: 0.12, // auffällig, wenn am Wechselrichter über 12 % weniger ankommt
  dayLitW: 20, // Zeitleiste: Licht, sobald die Anlage mehr als 20 W liefert
};

/**
 * Fenster der Zeitleiste unter „Paneele jetzt“: der helle Teil von heute, vor dem ersten Licht der von gestern.
 * total: Leistung der Anlage in W je Raster ab t0. Das Fenster beginnt und endet zu vollen Stunden.
 * Heute reicht es mindestens so weit wie gestern das Licht, damit die Achse über den Tag stehen bleibt.
 * Liefert { day: "today" | "yesterday", from, to, i0, last } oder null, wenn an beiden Tagen kein Licht war.
 * i0 ist das erste Raster im Fenster, last das letzte mit einem Wert.
 */
export function pvDayWindow(total, t0, step, now, minW = PV_LIMITS.dayLitW) {
  const n = total?.length ?? 0;
  const midnight = (ms) => {
    const d = new Date(ms);
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  };
  const clock = (ms) => {
    const d = new Date(ms);
    return d.getHours() * 60 + d.getMinutes();
  };
  // erste und letzte Minute mit Licht zwischen from und to, als Uhrzeit (Minuten ab Mitternacht)
  const lit = (from, to) => {
    let a = -1;
    let b = -1;
    for (let i = Math.max(0, Math.ceil((from - t0) / step)); i < n && t0 + i * step < to; i++) {
      if (total[i] > minW) {
        if (a < 0) a = i;
        b = i;
      }
    }
    if (a < 0) return null;
    const end = clock(t0 + (b + 1) * step);
    return [clock(t0 + a * step), end === 0 ? 1440 : end]; // Licht bis Mitternacht endet um 24 Uhr
  };
  const today = midnight(now);
  const yesterday = midnight(today - 1);
  const lt = lit(today, now);
  const ly = lit(yesterday, today);
  if (!lt && !ly) return null;
  const base = lt ? today : yesterday;
  const [a, b] = lt && ly ? [Math.min(lt[0], ly[0]), Math.max(lt[1], ly[1])] : lt || ly;
  const from = new Date(base);
  from.setHours(Math.floor(a / 60), 0, 0, 0);
  const to = new Date(base);
  to.setHours(Math.ceil(b / 60), 0, 0, 0);
  const i0 = Math.max(0, Math.round((from.getTime() - t0) / step));
  const end = Math.min(n, Math.round((to.getTime() - t0) / step));
  let last = -1;
  for (let i = i0; i < end; i++) if (isNum(total[i])) last = i;
  if (last < 0) return null;
  return { day: lt ? "today" : "yesterday", from: from.getTime(), to: to.getTime(), i0, last };
}

/** Was die Kacheln „Paneele“ zeigen können: Schlüssel der Optimierer-Sensoren, Knopf, Einheit. */
export const PV_TILE_METRICS = [
  { key: "power", label: "W", unit: "W" },
  { key: "voltage_in", label: "V", unit: "V" },
  { key: "current", label: "A", unit: "A" },
];

/**
 * Wert einer Kachel: { value, text, unit } für die gewählte Messgröße.
 * p: { power, vin, current } wie aus dem Zustand oder von der Zeitleiste.
 */
export function pvTileReading(p, metric = "power") {
  const value = { power: p.power, voltage_in: p.vin, current: p.current }[metric] ?? null;
  const unit = (PV_TILE_METRICS.find((m) => m.key === metric) || PV_TILE_METRICS[0]).unit;
  if (!isNum(value)) return { value: null, text: "–", unit };
  return { value, text: metric === "power" ? nf0.format(value) : nf1.format(value), unit };
}

/** Raster unter dem Finger; f ist die Stelle auf der Zeitleiste von 0 bis 1. Nie vor i0 und nie nach dem letzten Wert. */
export function pvDayIndex(win, t0, step, f) {
  const t = win.from + Math.min(1, Math.max(0, f)) * (win.to - win.from);
  return Math.min(win.last, Math.max(win.i0, Math.floor((t - t0) / step)));
}

/** Energie in kWh aus der Leistung in W, Raster i0 bis einschließlich i1. */
export function pvEnergy(vals, i0, i1, step) {
  let kwh = 0;
  for (let i = Math.max(0, i0); i <= i1 && i < vals.length; i++) if (isNum(vals[i])) kwh += (vals[i] * step) / 3.6e9;
  return kwh;
}

/**
 * Auswertung der Optimierer über einen Zeitraum, gedacht für Stundenwerte über 7 Tage.
 * input: { t0, step, n,
 *   panels: [{ label, string, power: [W], powerMin?: [W], tempMax?: [°C] }],
 *   strings: [{ name, mppt, panels: [label], inv?: [W] }], total?: [W] }
 * Liefert je Paneel, String und Tag die Energie und das Verhältnis zum Median seiner Vergleichsgruppe (String und Dachfläche, siehe pvFlaechen).
 */
export function pvAnalysis({ t0, step, n, panels, strings = [], total = null }) {
  const factor = step / 3.6e9;
  const L = PV_LIMITS;
  const dayOf = (b) => {
    const d = new Date(t0 + b * step);
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  };
  const days = [];
  const dayIdx = new Array(n);
  for (let b = 0; b < n; b++) {
    const d = dayOf(b);
    if (days.at(-1) !== d) days.push(d);
    dayIdx[b] = days.length - 1;
  }
  const byLabel = new Map(panels.map((p) => [p.label, p]));
  const sumDays = (arr) => {
    const out = new Array(days.length).fill(null);
    if (!arr) return out;
    for (let b = 0; b < n; b++) {
      if (!isNum(arr[b])) continue;
      out[dayIdx[b]] = (out[dayIdx[b]] ?? 0) + arr[b] * factor;
    }
    return out;
  };
  const groups = strings.length ? strings : [{ name: null, mppt: null, panels: panels.map((p) => p.label) }];
  const panelOut = [];
  const stringOut = [];
  for (const s of groups) {
    for (const g of s.flaechen || pvFlaechen(s.panels)) {
      const members = g.panels.map((label) => byLabel.get(label)).filter(Boolean);
      const kwhDays = new Map(members.map((p) => [p.label, sumDays(p.power)]));
      const med = days.map((_d, i) => median(members.map((p) => kwhDays.get(p.label)[i])));
      const valid = med.map((m) => isNum(m) && m >= L.dayMinKwh);
      // Energie je Stunde des Tages, nur an gültigen Tagen
      const hourly = new Map(members.map((p) => {
        const e = new Array(24).fill(0);
        for (let b = 0; b < n; b++) {
          if (valid[dayIdx[b]] && isNum(p.power[b])) e[new Date(t0 + b * step).getHours()] += p.power[b] * factor;
        }
        return [p.label, e];
      }));
      const medHour = Array.from({ length: 24 }, (_x, hr) => median(members.map((p) => hourly.get(p.label)[hr])) ?? 0);
      const peakHour = Math.max(0, ...medHour);
      for (const p of members) {
        const kd = kwhDays.get(p.label);
        let own = 0;
        let ref = 0;
        let validDays = 0;
        let below = 0;
        const ratios = days.map((_d, i) => {
          if (!valid[i] || !isNum(kd[i])) return null;
          own += kd[i];
          ref += med[i];
          validDays += 1;
          const r = kd[i] / med[i];
          if (r < L.weakRatio) below += 1;
          return r;
        });
        // längster Abschnitt aufeinanderfolgender Stunden unter der Schwelle
        let run = null;
        let cur = null;
        for (let hr = 0; hr < 24; hr++) {
          const considered = peakHour > 0 && medHour[hr] >= L.shadeHourShare * peakHour;
          const r = considered ? hourly.get(p.label)[hr] / medHour[hr] : null;
          if (r !== null && r < L.shadeRatio) {
            cur = cur ? { ...cur, to: hr + 1, own: cur.own + hourly.get(p.label)[hr], ref: cur.ref + medHour[hr] }
              : { from: hr, to: hr + 1, own: hourly.get(p.label)[hr], ref: medHour[hr] };
            if (!run || cur.to - cur.from > run.to - run.from) run = cur;
          } else {
            cur = null;
          }
        }
        // Aussetzer: Paneel auf 0 W, während die anderen im String liefern
        let dropouts = 0;
        if (members.length >= 3) {
          for (let b = 0; b < n; b++) {
            const mine = (p.powerMin || p.power)[b];
            if (!isNum(mine) || mine > L.dropoutW) continue;
            const others = median(members.filter((q) => q !== p).map((q) => (q.powerMin || q.power)[b]));
            if (isNum(others) && others >= L.dropoutOthersW) dropouts += 1;
          }
        }
        const temps = (p.tempMax || []).filter(isNum);
        panelOut.push({
          label: p.label, string: s.name, flaeche: g.name,
          kwh: kd.reduce((sum, v) => sum + (v ?? 0), 0),
          kwhDays: kd,
          ratioDays: ratios,
          ratio: ref > 0 ? own / ref : null,
          validDays, below,
          shade: run ? {
            from: run.from, to: run.to, ratio: run.ref > 0 ? run.own / run.ref : null,
            // Anteil am Median in den übrigen Stunden: liegt er hoch, erklärt der Schatten die Einbuße
            outside: (() => {
              let own2 = 0;
              let ref2 = 0;
              for (let hr = 0; hr < 24; hr++) {
                if (hr >= run.from && hr < run.to) continue;
                own2 += hourly.get(p.label)[hr];
                ref2 += medHour[hr];
              }
              return ref2 > 0 ? own2 / ref2 : null;
            })(),
          } : null,
          dropouts, dropoutMin: (dropouts * step) / 60000,
          tempMax: temps.length ? Math.max(...temps) : null,
        });
      }
    }
    const members = s.panels.map((label) => byLabel.get(label)).filter(Boolean);
    // Abgleich mit dem MPPT: nur Raster, in denen alle Optimierer des Strings und der MPPT einen Wert haben
    let tigo = 0;
    let inv = 0;
    let covered = 0;
    if (s.inv) {
      for (let b = 0; b < n; b++) {
        if (!isNum(s.inv[b]) || !members.length || members.some((p) => !isNum(p.power[b]))) continue;
        tigo += members.reduce((sum, p) => sum + p.power[b], 0) * factor;
        inv += Math.max(0, s.inv[b]) * factor;
        covered += 1;
      }
    }
    stringOut.push({
      name: s.name, mppt: s.mppt ?? null, panels: members.length,
      tigoKwh: covered ? tigo : null, invKwh: covered ? inv : null,
      dev: covered && inv >= 1 ? tigo / inv - 1 : null,
    });
  }
  const tigoDays = days.map((_d, i) => {
    const vals = panelOut.map((p) => p.kwhDays[i]).filter(isNum);
    return vals.length ? vals.reduce((x, y) => x + y, 0) : null;
  });
  return { t0, step, n, days, panels: panelOut, strings: stringOut, tigoDays, invDays: total ? sumDays(total) : null };
}

const hourSpan = (from, to) => `zwischen ${from} und ${to} Uhr`;

/**
 * Auffälligkeiten bei der PV aus pvAnalysis. faults: { count, minutes } aus dem Status des Wechselrichters.
 * Jede Aussage nennt ihre Zahlen; tone wie bei powerFindings.
 */
export function pvFindings(a, faults = null) {
  const out = [];
  if (!a) return out;
  const L = PV_LIMITS;
  const kwh = (v) => `${nf1.format(v)} kWh`;
  const where = (p) => (p.flaeche ? ` der Fläche ${p.flaeche}` : p.string ? ` im String ${p.string}` : "");
  if (faults && faults.count > 0) {
    out.push({ tone: "warn", area: "PV", title: "Der Wechselrichter meldete einen Fehler",
      text: `${faults.count}-mal, zusammen ${fmtDur(faults.minutes)}. Den genauen Fehlercode zeigt das Display oder die App des Wechselrichters.` });
  }
  const total = a.invDays?.some(isNum) ? a.invDays : a.tigoDays;
  if (total.some(isNum)) {
    const sum = total.reduce((x, y) => x + (y ?? 0), 0);
    let best = 0;
    total.forEach((v, i) => { if ((v ?? -1) > (total[best] ?? -1)) best = i; });
    if (sum >= 0.5) {
      out.push({ tone: "info", area: "PV", title: `PV-Ertrag ${kwh(sum)} in ${a.days.length} Tagen`,
        text: `Bester Tag: ${tfShortDay.format(new Date(a.days[best]))} mit ${kwh(total[best])}. ${a.invDays?.some(isNum) ? "Gemessen am Wechselrichter." : "Summe der Optimierer."}` });
    }
  }
  for (const s of a.strings) {
    if (s.dev === null) continue;
    const label = s.name ? `String ${s.name}` : "Optimierer";
    const at = s.mppt ? `am MPPT ${s.mppt}` : "am Wechselrichter";
    const numbers = `${label}: ${kwh(s.tigoKwh)} laut Tigo, ${kwh(s.invKwh)} ${at}.`;
    if (Math.abs(s.dev) <= L.matchDev) {
      out.push({ tone: "good", area: "PV", title: "Optimierer und Wechselrichter stimmen überein",
        text: `${numbers} Das sind ${fmtPct(Math.abs(s.dev))} Unterschied, so viel kosten Optimierer und Kabel.` });
    } else if (s.dev > L.lossDev) {
      out.push({ tone: "warn", area: "PV", title: `Am Wechselrichter kommt ${fmtPct(1 - 1 / (1 + s.dev))} weniger an`,
        text: `${numbers} Üblich sind wenige Prozent. Prüfe, ob alle Optimierer im richtigen String eingetragen sind und ob die Kabel in Ordnung sind.` });
    } else if (s.dev < -L.matchDev) {
      out.push({ tone: "info", area: "PV", title: "Der Wechselrichter misst mehr als die Optimierer",
        text: `${numbers} Das passt, wenn Module ohne Optimierer im String hängen oder einzelne Optimierer kein Label haben.` });
    } else {
      out.push({ tone: "info", area: "PV", title: `Optimierer messen ${fmtPct(s.dev)} mehr als der Wechselrichter`,
        text: `${numbers} Verluste in Optimierern und Kabeln erklären einen Teil davon.` });
    }
  }
  // Fällt ein Paneel nur zu bestimmten Stunden ab und liegt sonst im Rahmen, ist es Schatten, nicht dauerhaft schwächer
  const shadeOnly = (p) => p.shade && isNum(p.shade.outside) && p.shade.outside >= L.weakRatio;
  const weak = a.panels
    .filter((p) => p.validDays >= 3 && isNum(p.ratio) && p.ratio < L.weakRatio && p.below >= L.weakDayShare * p.validDays && !shadeOnly(p))
    .sort((x, y) => x.ratio - y.ratio);
  for (const p of weak.slice(0, 3)) {
    out.push({ tone: "warn", area: "PV", title: `Paneel ${p.label} liefert dauerhaft weniger`,
      text: `Im Mittel ${fmtPct(p.ratio)} des Medians${where(p)}, an ${p.below} von ${p.validDays} Tagen unter ${fmtPct(L.weakRatio)}. Mögliche Ursachen: Verschattung, Verschmutzung, ein Defekt am Modul oder am Optimierer.` });
  }
  const weakSet = new Set(weak.map((p) => p.label));
  const shaded = a.panels
    .filter((p) => p.shade && p.validDays >= 3 && !weakSet.has(p.label) && isNum(p.shade.ratio))
    .sort((x, y) => x.shade.ratio - y.shade.ratio);
  for (const p of shaded.slice(0, 3)) {
    out.push({ tone: "warn", area: "PV", title: `Paneel ${p.label} fällt ${hourSpan(p.shade.from, p.shade.to)} ab`,
      text: `In diesen Stunden ${fmtPct(p.shade.ratio)} des Medians${where(p)}, in den übrigen ${fmtPct(p.shade.outside)}, über den Tag ${fmtPct(p.ratio)}. Das sieht nach Schatten zu dieser Tageszeit aus, etwa von einem Baum, Kamin oder Nachbarhaus.` });
  }
  const dropped = a.panels.filter((p) => p.dropouts >= L.dropoutMinHours * (3.6e6 / a.step)).sort((x, y) => y.dropouts - x.dropouts);
  for (const p of dropped.slice(0, 3)) {
    const when = a.step >= 3600e3 ? `In ${p.dropouts} Stunden fiel er zeitweise` : `Zusammen ${fmtDur(p.dropoutMin)} lang fiel er`;
    out.push({ tone: "warn", area: "PV", title: `Optimierer ${p.label} meldet sich zeitweise nicht`,
      text: `${when} auf 0 W, während die anderen${where(p)} Strom lieferten. Das deutet auf eine abreißende Funkverbindung zum TAP oder einen Optimierer, der abschaltet.` });
  }
  for (const p of a.panels.filter((x) => isNum(x.tempMax) && x.tempMax >= L.hotC).sort((x, y) => y.tempMax - x.tempMax).slice(0, 2)) {
    out.push({ tone: "warn", area: "PV", title: `Optimierer ${p.label} wurde ${nf0.format(p.tempMax)} °C heiß`,
      text: "Optimierer sitzen hinter dem Modul. Ist es dort deutlich wärmer als bei den anderen, lohnt ein Blick auf Hinterlüftung und Montage." });
  }
  const rated = a.panels.filter((p) => p.validDays >= 3 && isNum(p.ratio));
  if (rated.length >= 2 && !weak.length && !shaded.length && rated.every((p) => p.ratio >= L.evenRatio)) {
    const low = rated.reduce((x, y) => (y.ratio < x.ratio ? y : x));
    out.push({ tone: "good", area: "PV", title: "Alle Paneele liefern gleichmäßig",
      text: `Das schwächste, ${low.label}, erreicht ${fmtPct(low.ratio)} des Medians${where(low) || " seines Strings"}.` });
  }
  return out;
}

/* ------------------------------------------------------------- PV-Export */

export const PV_EXPORT_RANGES = [
  { hours: 24, step: 300e3, period: "5minute", label: "24 Stunden", detail: "ein Wert je 5 Minuten" },
  { hours: 168, step: 300e3, period: "5minute", label: "7 Tage", detail: "ein Wert je 5 Minuten" },
  { hours: 720, step: 3600e3, period: "hour", label: "30 Tage", detail: "ein Wert je Stunde" },
];

export const PV_PANEL_METRICS = [
  ["power", "leistung_w"], ["voltage_in", "spannung_ein_v"], ["voltage_out", "spannung_aus_v"],
  ["current", "strom_a"], ["temperature", "temperatur_c"], ["pwm", "pwm"],
];

/**
 * CSV mit vier Tabellen, jede beginnt mit "# tabelle: name":
 *   anlage        – Wechselrichter, MPPT und Summe der Optimierer je Raster
 *   paneele       – eine Zeile je Raster und Paneel; Nachtzeilen ohne Werte entfallen
 *   tage_paneele  – Ertrag je Tag und Paneel, Anteil am Median im String, Spitze, Temperatur, Aussetzer
 *   tage_anlage   – Tageswerte des Wechselrichters und der Optimierer
 * system: [{ name, entity, unit, values }]; panels: [{ label, string, values: { power: [...], ... } }]
 * analysis: pvAnalysis über dasselbe Raster; counters: { pv, load, imp, exp } je Tag (Startzeit -> kWh)
 */
export function buildPvExport({ version, created, t0, step, n, system, panels, analysis, counters = {}, faultsByDay = {}, settings, entities }) {
  const line = (cells) => cells.map(csvCell).join(",");
  const filled = (b) => system.some((col) => col.values[b] !== null && col.values[b] !== undefined)
    || panels.some((p) => Object.values(p.values).some((arr) => isNum(arr?.[b])));
  let first = 0;
  let last = n - 1;
  while (first < n && !filled(first)) first++;
  while (last >= first && !filled(last)) last--;
  const rows = Math.max(0, last - first + 1);

  const sysRows = [];
  for (let b = first; b <= last; b++) sysRows.push(line([isoLocal(t0 + b * step), ...system.map((col) => col.values[b])]));
  const panelRows = [];
  for (let b = first; b <= last; b++) {
    for (const p of panels) {
      const vals = PV_PANEL_METRICS.map(([key]) => p.values[key]?.[b] ?? null);
      const [power, , , , temp] = vals;
      if (vals.every((v) => v === null) || (!(power > 0) && temp === null)) continue;
      panelRows.push(line([isoLocal(t0 + b * step), p.label, p.string ?? "", ...vals]));
    }
  }
  const dayRows = [];
  const sysDayRows = [];
  const date = (ms) => isoLocal(ms).slice(0, 10);
  if (analysis) {
    analysis.days.forEach((day, i) => {
      for (const p of analysis.panels) {
        const values = panels.find((x) => x.label === p.label)?.values || {};
        let peak = null;
        let hot = null;
        for (let b = 0; b < n; b++) {
          const d = new Date(t0 + b * step);
          d.setHours(0, 0, 0, 0);
          if (d.getTime() !== day) continue;
          if (isNum(values.power?.[b])) peak = Math.max(peak ?? -Infinity, values.power[b]);
          if (isNum(values.temperature?.[b])) hot = Math.max(hot ?? -Infinity, values.temperature[b]);
        }
        if (p.kwhDays[i] === null && peak === null) continue;
        dayRows.push(line([date(day), p.label, p.string ?? "", p.kwhDays[i], p.ratioDays[i], peak, hot]));
      }
      // Der erste Tag liegt meist nur zum Teil im Zeitraum; die Zähler würden den ganzen Tag zählen
      const partial = day < t0;
      const count = (key) => (partial ? null : counters[key]?.[day] ?? null);
      const tigo = analysis.tigoDays[i];
      const inv = count("pv") ?? analysis.invDays?.[i] ?? null;
      sysDayRows.push(line([date(day), inv, tigo, isNum(tigo) && inv > 0 ? tigo / inv - 1 : null,
        count("load"), count("imp"), count("exp"), faultsByDay[day] ?? null]));
    });
  }
  const meta = [
    "Solar Export Photovoltaik",
    `version: ${version}`,
    `erstellt: ${isoLocal(created)}`,
    `von: ${rows ? isoLocal(t0 + first * step) : ""}`,
    `bis: ${rows ? isoLocal(Math.min(created, t0 + (last + 1) * step)) : ""}`,
    `raster_sekunden: ${step / 1000}`,
    "quelle: Langzeitstatistik von Home Assistant (Mittelwert je Raster); Status aus dem Verlauf",
    "zeit: Beginn des Rasters in Ortszeit; zahlen mit Dezimalpunkt; leer = kein Wert",
    "tabellen: anlage, paneele, tage_paneele, tage_anlage; jede beginnt mit '# tabelle: name'",
    "anlage.tigo_*: Summe der Eingangsleistung der Optimierer; wr_*: Messwerte des Wechselrichters",
    "paneele: Zeilen ohne Leistung und ohne Temperatur (Nacht) entfallen; pwm ist der Rohwert 0 bis 255",
    "tage_paneele.anteil_am_median: Ertrag geteilt durch den Median der Paneele im selben String und auf derselben Dachfläche; leer an Tagen unter "
      + `${String(PV_LIMITS.dayMinKwh).replace(".", ",")} kWh je Paneel`,
    "tage_anlage.wr_erzeugung_kwh: Zähler des Wechselrichters, sonst aus der Leistung aufsummiert; abweichung = tigo / wr - 1",
    "tage_anlage: liegt der erste Tag nur zum Teil im Zeitraum, ist er aus der Leistung aufsummiert und die übrigen Zähler bleiben leer",
    ...Object.entries(settings || {}).map(([k, v]) => `einstellung.${k}: ${v ?? ""}`),
    ...system.map((col) => `spalte.anlage.${col.name}: ${col.entity || "nicht hinterlegt"}${col.unit ? ` [${col.unit}]` : ""}`),
    ...panels.map((p) => `paneel.${p.label}: string ${p.string ?? "–"}; ${Object.values(p.entities || {}).join(", ")}`),
    ...Object.entries(entities || {}).map(([k, v]) => `quelle.${k}: ${v || "nicht hinterlegt"}`),
  ];
  const out = [
    ...meta.map((m) => `# ${String(m).replace(/[\r\n]+/g, " ")}`),
    "# tabelle: anlage", line(["zeit", ...system.map((col) => col.name)]), ...sysRows,
    "# tabelle: paneele", line(["zeit", "paneel", "string", ...PV_PANEL_METRICS.map(([, name]) => name)]), ...panelRows,
    "# tabelle: tage_paneele",
    line(["datum", "paneel", "string", "ertrag_kwh", "anteil_am_median", "spitze_w", "temperatur_max_c"]), ...dayRows,
    "# tabelle: tage_anlage",
    line(["datum", "wr_erzeugung_kwh", "tigo_kwh", "abweichung", "wr_hausverbrauch_kwh", "wr_netzbezug_kwh", "wr_einspeisung_kwh", "wr_fehler_min"]),
    ...sysDayRows,
  ];
  return { csv: `﻿${out.join("\r\n")}\r\n`, rows, panelRows: panelRows.length, days: sysDayRows.length };
}

/* ------------------------------------------------------------ Aussehen */

/** Tokens von „Anthrazit & Gold“ (Abschrift aus MOVA Cockpit, design.ts), dunkel und hell. */
export const TOKENS = `
:host {
  --ds-bg: #151412; --ds-surface: #1f1e1b; --ds-surface-2: #2a2925; --ds-surface-3: #353430;
  --ds-line: rgba(255, 248, 235, 0.08); --ds-glass: rgba(42, 41, 37, 0.72);
  --ds-text: #f5f2eb; --ds-text-2: #bdb7ab; --ds-text-3: #8d887e;
  --ds-gold: #edc96e; --ds-gold-soft: rgba(237, 201, 110, 0.16); --ds-gold-text: #edc96e; --ds-on-gold: #1d1b16;
  --ds-ok: #7cc59a; --ds-warn: #e9a95a; --ds-error: #e8735f; --ds-info: #8bb8dc;
  --ds-radius-l: 24px; --ds-radius-m: 16px; --ds-radius-s: 12px; --ds-pill: 999px; --ds-gap: 12px;
  --ds-shadow: 0 8px 24px rgba(0, 0, 0, 0.35); --ds-blur: blur(18px) saturate(140%);
  --ds-ease: cubic-bezier(0.2, 0.8, 0.2, 1);
}
:host([hell]) {
  --ds-bg: #f3efe6; --ds-surface: #fffdf8; --ds-surface-2: #ece6da; --ds-surface-3: #e0d9cb;
  --ds-line: rgba(40, 34, 20, 0.1); --ds-glass: rgba(255, 253, 248, 0.78);
  --ds-text: #1f1d19; --ds-text-2: #5c574d; --ds-text-3: #7a7468;
  --ds-gold: #e2b54d; --ds-gold-soft: rgba(201, 150, 40, 0.16); --ds-gold-text: #8a6410; --ds-on-gold: #1f1d19;
  --ds-ok: #2f8a57; --ds-warn: #b86a12; --ds-error: #c2412d; --ds-info: #2f6f9f;
  --ds-shadow: 0 6px 20px rgba(60, 45, 15, 0.12);
}
`;

/** Bausteine von Home Assistant (Menüknopf, Dialoge) auf die Tokens. */
const HA_BRIDGE = `
:host {
  --primary-color: var(--ds-gold); --text-primary-color: var(--ds-on-gold);
  --primary-background-color: var(--ds-bg); --secondary-background-color: var(--ds-surface-2);
  --card-background-color: var(--ds-surface); --primary-text-color: var(--ds-text);
  --secondary-text-color: var(--ds-text-2); --divider-color: var(--ds-line);
}
`;

export const TABS = [["now", "Jetzt"], ["history", "Verlauf"], ["compare", "Vergleich"], ["analysis", "Auswertung"], ["money", "Ertrag"]];

const NAV_ICON = {
  now: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>',
  history: '<path d="M4 19h16"/><path d="M4 15l4.5-5 3.5 3 6-7"/>',
  compare: '<rect x="3.5" y="5" width="7" height="14" rx="1.5"/><rect x="13.5" y="9" width="7" height="10" rx="1.5"/>',
  analysis: '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1 2V16h5.2v-.2c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/>',
  money: '<circle cx="12" cy="12" r="8.5"/><path d="M15 8.8a3.6 3.6 0 1 0 0 6.4M7.5 11h5M7.5 13.2h5"/>',
};

/** Linien-Icon eines Reiters (24×24, Strichstärke wie in Portier und Dimplex). */
export function navIcon(id) {
  return `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${NAV_ICON[id] ?? ""}</svg>`;
}

/** Reiter aus der Adresse (?tab=verlauf oder ?tab=history), sonst null. */
export function tabFromQuery(search) {
  const raw = new URLSearchParams(search || "").get("tab");
  if (!raw) return null;
  const alias = { jetzt: "now", verlauf: "history", vergleich: "compare", auswertung: "analysis", ertrag: "money" };
  const key = alias[raw.toLowerCase()] ?? raw.toLowerCase();
  return TABS.some(([k]) => k === key) ? key : null;
}

/* ---------------------------------------------------------------- Ertrag */

const settingsPath = () => `/config/integrations/integration/${DOMAIN}`;

const MENGEN = {
  erzeugung: "Erzeugung", netzbezug: "Netzbezug", einspeisung: "Einspeisung",
  akku_laden: "Akku laden", akku_entladen: "Akku entladen", wallbox: "Wallbox",
};

/**
 * Zeilen „Woher die Werte kommen“ aus der Antwort von solar/config:
 * [{ menge, quelle, entity, warn }]. warn sagt, warum ein gewählter Zähler gerade nicht gilt.
 */
export function herkunftZeilen(herkunft) {
  return (herkunft || []).map((z) => {
    const netz = z.menge === "netzbezug" || z.menge === "einspeisung";
    const warn = z.grund === "fehlt" ? `${z.gewaehlt} gibt es nicht, vermutlich umbenannt.`
      : z.grund === "ohne_statistik" ? `${z.gewaehlt} hat keine Zählerstatistik.` : "";
    return {
      menge: MENGEN[z.menge] || z.menge,
      quelle: z.quelle === "wechselrichter" ? (z.ersatz ? "Wechselrichter (Ersatz)" : "Wechselrichter")
        : netz ? "Netzzähler" : "eigener Zähler",
      entity: z.entity,
      warn,
    };
  });
}

/** Kurzer Zusatz an einer Kachel: „Netzzähler“ oder „Wechselrichter“; leer, wenn unbekannt. */
export function quelleVon(herkunft, menge) {
  const z = (herkunft || []).find((x) => x.menge === menge);
  return !z ? "" : z.quelle === "wechselrichter" ? "Wechselrichter" : "Netzzähler";
}

/**
 * Eigenverbrauch und Verbrauch eines Tages aus Erzeugung, Bezug und Einspeisung in kWh.
 * Verbrauch = Erzeugung − Einspeisung + Bezug (Haus und Akku, whole: true); fehlt etwas davon,
 * gilt der Hausverbrauch, den der Wechselrichter zählt (load).
 */
export function tagesBilanz({ pv, imp, exp, load }) {
  const known = isNum(pv) && isNum(exp);
  const own = known ? Math.max(0, pv - exp) : null;
  const whole = known && isNum(imp);
  return { selfUse: known && pv > 0 ? clamp01(own / pv) : null, use: whole ? own + imp : load ?? null, whole };
}

/** So weit darf ein zweiter Tipp neben der Ablesung liegen, damit er sie schließt (Pixel). */
export const TAP_CLOSE_PX = 14;
/** Höhe des Kopfs, unter dem das Kästchen der Ablesung sichtbar bleiben soll (Pixel). */
const READOUT_HEAD_PX = 72;

/**
 * Ablesung in Diagrammen. Maus: Sie folgt dem Zeiger und geht beim Verlassen weg. Finger: Ein Tipp
 * zeigt sie, und sie bleibt stehen; waagrecht wischen verschiebt sie, ein Tipp auf dieselbe Stelle
 * oder neben das Diagramm schließt sie. Nach dem Neuzeichnen steht sie wieder an derselben Uhrzeit.
 * g: { n, t0, step } Raster; at(px): Raster an dieser Stelle oder null; x(i): Mitte des Rasters in px;
 * show(i) zeichnet und liefert false, wenn es dort nichts gibt; hide() blendet aus. tip: das Kästchen
 * mit den Werten; es rückt auf die Höhe des Fingers und in den sichtbaren Teil hoher Diagramme.
 */
export function bindReadout(host, { g, at, x, show, hide, tip = null }) {
  const px = (ev) => ev.clientX - host.getBoundingClientRect().left;
  const place = () => {
    if (!tip) return;
    const rect = host.getBoundingClientRect();
    const top = Math.max(4, READOUT_HEAD_PX - rect.top);
    const wish = isNum(host.readoutY) ? host.readoutY - tip.offsetHeight / 2 : top;
    tip.style.top = `${Math.max(top, Math.min(wish, rect.height - tip.offsetHeight))}px`;
  };
  const close = () => { host.readoutAt = null; host.readoutY = null; hide(); };
  const open = (i, keep) => {
    if (i === null || show(i) === false) { close(); return; }
    host.readoutAt = keep ? g.t0 + (i + 0.5) * g.step : null;
    place();
  };
  let press = null;
  host.onpointerdown = (ev) => {
    if (ev.pointerType === "mouse") { open(at(px(ev)), false); return; }
    press = { x: px(ev), y: ev.clientY - host.getBoundingClientRect().top, moved: false };
  };
  host.onpointermove = (ev) => {
    if (ev.pointerType === "mouse") { open(at(px(ev)), false); return; }
    if (!press) return;
    if (Math.abs(px(ev) - press.x) > 8) press.moved = true;
    if (!press.moved || at(px(ev)) === null) return;
    host.readoutY = press.y;
    open(at(px(ev)), true);
  };
  host.onpointerup = (ev) => {
    if (ev.pointerType === "mouse" || !press) return;
    const tapped = !press.moved;
    press = null;
    if (!tapped) return;
    const i = at(px(ev));
    const shown = isNum(host.readoutAt) ? Math.floor((host.readoutAt - g.t0) / g.step) : null;
    if (i === null || (shown !== null && (shown === i || Math.abs(x(shown) - px(ev)) <= TAP_CLOSE_PX))) close();
    else {
      host.readoutY = ev.clientY - host.getBoundingClientRect().top;
      open(i, true);
    }
  };
  host.onpointercancel = () => { press = null; };
  host.onpointerleave = (ev) => { if (ev.pointerType === "mouse") close(); };
  if (isNum(host.readoutAt)) {
    const i = Math.floor((host.readoutAt - g.t0) / g.step);
    if (i >= 0 && i < g.n) open(i, true);
    else close();
  }
}

const MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];

/** Betrag in Euro, deutsch; ab 1.000 € ohne Cent. */
export function fmtEuro(v) {
  if (v === null || v === undefined || !Number.isFinite(v)) return "–";
  const digits = Math.abs(v) >= 1000 ? 0 : 2;
  return `${v.toLocaleString("de-DE", { minimumFractionDigits: digits, maximumFractionDigits: digits })} €`;
}

/** "2033-05-14" oder "2033-05" → "Mai 2033". */
export function fmtMonat(iso) {
  const [y, mo] = String(iso || "").split("-").map(Number);
  return y && mo ? `${MONATE[mo - 1]} ${y}` : "–";
}

/** Abstand bis zu einem Tag in Jahren und Monaten: "in 6 Jahren und 5 Monaten". */
export function bisText(iso, now) {
  if (!iso) return "";
  const [y, mo] = iso.split("-").map(Number);
  const d = new Date(now);
  let months = (y - d.getFullYear()) * 12 + (mo - 1 - d.getMonth());
  if (months <= 0) return "in diesem Monat";
  const jahre = Math.floor(months / 12);
  months %= 12;
  const parts = [];
  if (jahre) parts.push(jahre === 1 ? "1 Jahr" : `${jahre} Jahren`);
  if (months) parts.push(months === 1 ? "1 Monat" : `${months} Monaten`);
  return `in ${parts.join(" und ").replace(/^1 Jahr$/, "einem Jahr")}`;
}

/** Ersparnis je Monat aufaddiert, beginnend beim Startwert: [{ monat, euro, kum }]. */
export function ertragKurve(monate, startwert = 0) {
  let kum = startwert || 0;
  return (monate || []).map((m) => {
    kum += m.euro || 0;
    return { monat: m.monat, euro: m.euro || 0, kum: Math.round(kum * 100) / 100 };
  });
}

const SUMMEN = ["euro", "erzeugung_kwh", "eigenverbrauch_kwh", "einspeisung_kwh", "bezug_kwh", "verbrauch_kwh",
  "ohne_pv_euro", "mit_pv_euro", "akku_euro", "akku_entladen_kwh", "wallbox_kwh", "wallbox_solar_kwh", "wallbox_solar_euro"];

/** Summen über Monate; ein Feld ist null, wenn es in keinem Monat vorkommt. voll[feld]: in jedem Monat vorhanden. */
export function ertragSumme(monate) {
  const out = { monate: 0, voll: {} };
  for (const key of SUMMEN) { out[key] = null; out.voll[key] = true; }
  for (const m of monate || []) {
    out.monate += 1;
    for (const key of SUMMEN) {
      const v = m[key];
      if (v === null || v === undefined) { out.voll[key] = false; continue; }
      out[key] = (out[key] ?? 0) + v;
    }
  }
  for (const key of SUMMEN) if (out[key] !== null) out[key] = Math.round(out[key] * 100) / 100;
  return out;
}

/** Summen je Jahr mit Eigenverbrauchsquote, Autarkie (%) und Ertrag je kWp; Autarkie nur, wenn jeder Monat einen Bezug hat. */
export function ertragJahre(monate, kwp = 0) {
  const jahre = new Map();
  for (const m of monate || []) {
    const jahr = m.monat.slice(0, 4);
    if (!jahre.has(jahr)) jahre.set(jahr, []);
    jahre.get(jahr).push(m);
  }
  return [...jahre.entries()].map(([jahr, list]) => {
    const z = ertragSumme(list);
    const erz = z.erzeugung_kwh ?? 0, eigen = z.eigenverbrauch_kwh ?? 0;
    return {
      jahr, monate: z.monate, euro: z.euro ?? 0,
      erzeugung: Math.round(erz), eigen: Math.round(eigen), einspeisung: Math.round(z.einspeisung_kwh ?? 0),
      quote: erz > 0 ? Math.round((eigen / erz) * 1000) / 10 : null,
      autarkie: z.voll.bezug_kwh && eigen + (z.bezug_kwh ?? 0) > 0 ? Math.round((eigen / (eigen + z.bezug_kwh)) * 1000) / 10 : null,
      jeKwp: kwp > 0 ? Math.round(erz / kwp) : null,
      summe: z,
    };
  });
}

/** Die letzten n Monate mit Erzeugung und derselbe Monat im Vorjahr (null, wenn nicht erfasst). */
export function vorjahrMonate(monate, n = 12) {
  const map = new Map((monate || []).map((m) => [m.monat, m]));
  return (monate || []).slice(-n).map((m) => {
    const [y, mo] = m.monat.split("-");
    const vor = map.get(`${Number(y) - 1}-${mo}`);
    return { monat: m.monat, kwh: m.erzeugung_kwh ?? null, vorjahr: vor?.erzeugung_kwh ?? null };
  });
}

/** Veränderung in Prozent, gerundet; null ohne Vergleich. */
export function prozentDiff(jetzt, vorher) {
  if (jetzt === null || jetzt === undefined || !vorher) return null;
  return Math.round(((jetzt - vorher) / vorher) * 100);
}

/** Monatsindex (Jahr × 12 + Monat − 1) aus "2026-12" oder "2026-12-20". */
export function monatIndex(iso) {
  const [y, mo] = String(iso).split("-").map(Number);
  return y * 12 + mo - 1;
}

/* --------------------------------------------------------------- Hausbild */

const nf2 = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** Darunter gilt eine Leistung im Hausbild als 0: Zähler und Akku rauschen um ein paar Watt. */
export const HAUS_RUHE_W = 30;

/**
 * Leistungen für das Hausbild. netz: Bezug positiv, akku: Entladen positiv, alles in W.
 * undefined heißt nicht gewählt (kein Schild), null heißt gewählt, aber gerade ohne Wert.
 * Haus = Dach + Netz + Akku − Wallbox; fehlt ein gewählter Wert, bleibt es unbekannt.
 */
export function hausWerte({ pv, netz, akku, soc, wallbox }) {
  const watt = (v) => (!isNum(v) ? "–" : fmtKw(Math.abs(v) < HAUS_RUHE_W ? 0 : Math.abs(v)));
  const richtung = (v, plus, minus, ruhe) => (!isNum(v) ? "kein Wert" : v >= HAUS_RUHE_W ? plus : v <= -HAUS_RUHE_W ? minus : ruhe);
  const aktiv = (v) => isNum(v) && Math.abs(v) >= HAUS_RUHE_W;
  const out = {};
  if (netz !== undefined) {
    const teile = [pv, netz, akku === undefined ? 0 : akku, wallbox === undefined ? 0 : wallbox];
    const haus = teile.every(isNum) ? Math.max(0, teile[0] + teile[1] + teile[2] - teile[3]) : null;
    out.haus = { w: haus, wert: watt(haus), text: haus === null ? "kein Wert" : "verbraucht", aktiv: aktiv(haus) };
    out.netz = { w: netz, wert: watt(netz), text: richtung(netz, "Bezug", "eingespeist", "kein Bezug"), aktiv: aktiv(netz) };
  }
  if (wallbox !== undefined) {
    const laedt = aktiv(wallbox);
    out.auto = { w: wallbox, wert: isNum(wallbox) && !laedt ? "Aus" : watt(wallbox), text: isNum(wallbox) ? (laedt ? "lädt" : "lädt nicht") : "kein Wert", aktiv: laedt };
  }
  if (akku !== undefined || soc !== undefined) {
    const fluss = richtung(akku, `gibt ${watt(akku)} ab`, `lädt ${watt(akku)}`, "ruht");
    out.akku = soc === undefined
      ? { w: akku, wert: watt(akku), text: richtung(akku, "gibt ab", "lädt", "ruht"), aktiv: aktiv(akku) }
      : { w: akku ?? null, wert: isNum(soc) ? `${nf0.format(soc)} %` : "–", text: akku === undefined ? "geladen" : fluss, aktiv: aktiv(akku) };
  }
  return out;
}

/** Alle Entitäts-IDs in beliebig verschachtelten Angaben (Einstellungen, Anordnung der Optimierer). */
export function entitaetenIn(...quellen) {
  const ids = new Set();
  const suche = (x) => {
    if (typeof x === "string") {
      if (/^[a-z_]+\.[a-z0-9_]+$/.test(x)) ids.add(x);
    } else if (x && typeof x === "object") Object.values(x).forEach(suche);
  };
  quellen.forEach(suche);
  return ids;
}

/** Schreibt nur, was sich geändert hat: Jedes Neuschreiben zeichnet den Bereich neu, am Handy sichtbar beim Scrollen. */
function setzeText(el, text) {
  if (el.textContent !== text) el.textContent = text;
}

/** Tag- oder Nachtbild: Liefert das Dach, ist Tag, sonst entscheidet die Sonne in Home Assistant. */
export function hausZeit(pv, sonne) {
  return !(pv > HAUS_RUHE_W) && sonne === "below_horizon" ? "nacht" : "tag";
}

/** Große Zahl im Hausbild: [Wert, Einheit]. */
export function hausZahl(w) {
  if (!isNum(w)) return ["–", "kW"];
  if (Math.abs(w) < HAUS_RUHE_W) return ["0", "W"];
  return Math.abs(w) < 1000 ? [nf0.format(w), "W"] : [nf2.format(w / 1000), "kW"];
}

/** So lange nach der letzten Scrollbewegung wird nicht neu gezeichnet. */
const SCROLL_RUHE_MS = 200;

/** Worauf die Linien zeigen, als Anteil des Bildes (haus-tag.webp und haus-nacht.webp sind deckungsgleich). */
const HAUS_ZIELE = { akku: [0.715, 0.36], haus: [0.21, 0.7], netz: [0.51, 0.86], auto: [0.678, 0.673] };

const HAUS_TEILE = [
  ["akku", "Akku", '<rect x="6" y="6" width="12" height="15" rx="2"/><path d="M10 3h4M9.5 17h5M9.5 13.5h5"/>'],
  ["haus", "Haus", '<path d="M4 11l8-7 8 7M6 10v10h12V10M10 20v-5h4v5"/>'],
  ["netz", "Netz", '<path d="M12 3l-5 18M12 3l5 18M8 9h8M6 9l6-6 6 6M9 15h6"/>'],
  ["auto", "Auto", '<path d="M4 16v-4l2-5h12l2 5v4zM4 12h16M6 16v2M18 16v2"/>'],
];

export const STYLE = `
${TOKENS}
${HA_BRIDGE}
:host {
  --ink: var(--ds-text); --ink-2: var(--ds-text-2); --ink-3: var(--ds-text-3);
  --plane: var(--ds-bg); --surface: var(--ds-surface); --surface-2: var(--ds-surface-2);
  --rule: var(--ds-line); --accent: var(--ds-gold); --radius: var(--ds-radius-l);
  /* PV in Gold, Strings und MPPT kühl und warm, Warnung rot */
  --c-pv: var(--ds-gold); --c-return: var(--ds-info); --c-store: #d9894f; --c-warn: var(--ds-error);
  --p1: #8bb8dc; --p2: #e9a95a; --p3: #7cc59a; --p4: #edc96e; --p5: #e58fb0; --p6: #b5d36a; --p7: #a99be8;
  display: flex; flex-direction: column; min-height: 100vh;
  background: var(--plane); color: var(--ink);
  font-family: var(--ha-font-family-body, Roboto, system-ui, sans-serif);
  font-size: 15px; line-height: 1.45; -webkit-font-smoothing: antialiased;
}
:host([hell]) { --c-store: #b5612a; --p1: #2f6f9f; --p2: #b86a12; --p3: #2f8a57; --p4: #a07a12; --p5: #b3477a; --p6: #5d7f12; --p7: #6250d6; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
button, input, select { font: inherit; color: inherit; -webkit-tap-highlight-color: transparent; }
:focus-visible { outline: 2px solid var(--ds-gold); outline-offset: 2px; }
a { color: var(--ds-gold-text); }

/* Home Assistant rückt das Panel um die Statusleiste des Handys ein (--oben). Der Kopf reicht bis unter sie,
   sonst schöbe er sich beim Scrollen samt Tagesauswahl hinter Uhr und Notch. */
.bar { --oben: var(--safe-area-inset-top, 0px); position: sticky; top: 0; z-index: 5; display: flex; flex-wrap: wrap; align-items: center; gap: 4px;
  min-height: calc(var(--header-height, 56px) + var(--oben)); margin-top: calc(-1 * var(--oben)); padding: var(--oben) 12px 0;
  background: var(--ds-glass); -webkit-backdrop-filter: var(--ds-blur); backdrop-filter: var(--ds-blur); color: var(--ink); }
.bar h1 { flex: 1; margin: 0 0 0 8px; font-size: 20px; font-weight: 600; letter-spacing: -0.01em; }
.bar .settings { display: grid; place-items: center; width: 40px; height: 40px; border-radius: 50%; color: var(--ink-2); }
.bar .settings:hover { background: var(--surface-2); }

/* Gezeigter Tag im Kopf: Pfeile, Tag, „Heute“ */
.daypick { display: flex; align-items: center; gap: 2px; padding: 3px; border-radius: var(--ds-pill); background: var(--surface-2); }
.day-step { display: grid; place-items: center; width: 34px; height: 34px; padding: 0; border: 0; border-radius: 50%; background: none; color: var(--ink); cursor: pointer; }
.day-step svg { fill: currentColor; }
.day-step:disabled { opacity: 0.3; cursor: default; }
.day-label { display: grid; min-width: 6.5em; text-align: center; line-height: 1.15; }
.day-label b { font-size: 14px; font-weight: 600; white-space: nowrap; }
.day-label small { color: var(--ink-2); font-size: 11px; white-space: nowrap; }
.day-today { min-height: 30px; padding: 0 12px; border: 0; border-radius: var(--ds-pill); background: var(--ds-gold-soft); color: var(--ds-gold-text); cursor: pointer; font-size: 13px; font-weight: 600; }
.day-today:disabled { display: none; }

.nav { position: sticky; bottom: 12px; z-index: 5; display: flex; gap: 4px; width: calc(100% - 24px); max-width: 560px; margin: 0 auto 12px; padding: 6px;
  border: 1px solid var(--ds-line); border-radius: var(--ds-pill); background: var(--ds-glass);
  -webkit-backdrop-filter: var(--ds-blur); backdrop-filter: var(--ds-blur); box-shadow: var(--ds-shadow); }
.nav button { flex: 1 1 0; min-width: 0; min-height: 48px; display: flex; align-items: center; justify-content: center; gap: 6px; padding: 0 8px;
  border: 0; border-radius: var(--ds-pill); background: none; color: var(--ink-2); cursor: pointer; font-size: 14px; font-weight: 600; white-space: nowrap;
  transition: background .25s var(--ds-ease), color .2s, flex-grow .25s var(--ds-ease); }
.nav button svg { flex: none; }
.nav button span { overflow: hidden; text-overflow: ellipsis; }
.nav button:not([aria-selected="true"]) span { display: none; }
.nav button[aria-selected="true"] { flex-grow: 4.6; background: var(--ds-gold); color: var(--ds-on-gold); }

main { flex: 1; width: 100%; max-width: 1140px; margin: 0 auto; padding: 16px 24px 24px; }
section { background: var(--surface); border-radius: var(--radius); padding: 20px 22px; }
section + section { margin-top: 16px; }
h2 { margin: 0 0 14px; font-size: 17px; font-weight: 600; letter-spacing: -0.005em; }
h3 { margin: 0 0 8px; font-size: 14px; font-weight: 600; }
.headline { margin: 2px 0 8px; font-size: 30px; line-height: 1.16; font-weight: 600; letter-spacing: -0.02em; text-wrap: balance; }
.headline em { font-style: normal; color: var(--ds-gold-text); }
.reason { margin: 0; color: var(--ink-2); font-size: 16px; max-width: 46em; }
.src { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 10px 18px; margin: 0; }
.src dt { color: var(--ink-2); }
.src dd { margin: 0; }
.src small { display: block; color: var(--ink-2); font-size: 12px; overflow-wrap: anywhere; }
.src small.warn { color: var(--ds-error); }
.note { margin: 12px 0 0; padding: 12px 14px; border-radius: var(--ds-radius-s); background: color-mix(in srgb, var(--ds-info) 13%, transparent); font-size: 14px; max-width: 46em; }
.note.error { background: color-mix(in srgb, var(--ds-error) 13%, transparent); }
.note a { color: inherit; font-weight: 600; }

.seg { display: inline-flex; flex-wrap: wrap; gap: 4px; padding: 3px; border-radius: var(--ds-pill); background: var(--surface-2); }
.seg button { min-height: 32px; padding: 0 12px; border: 0; border-radius: var(--ds-pill); background: none; color: var(--ink-2); cursor: pointer; font-size: 13px; font-weight: 600;
  transition: background .25s var(--ds-ease), color .2s; }
.seg button[aria-pressed="true"] { background: var(--ds-gold); color: var(--ds-on-gold); }
.plain, .solid { min-height: 36px; padding: 0 14px; border-radius: var(--ds-pill); cursor: pointer; font-size: 13px; font-weight: 600;
  transition: background .2s var(--ds-ease), transform .2s var(--ds-ease); }
.plain { border: 1px solid var(--rule); background: var(--surface-2); }
.plain[aria-pressed="true"] { background: var(--ds-gold-soft); color: var(--ds-gold-text); border-color: transparent; }
.solid { border: 0; background: var(--ds-gold); color: var(--ds-on-gold); }
.plain:active:not(:disabled), .solid:active:not(:disabled) { transform: scale(.97); }
.plain:disabled, .solid:disabled { opacity: 0.45; cursor: default; }
.head-info { display: flex; align-items: center; gap: 10px; margin: 0 0 14px; }
.head-info h2 { margin: 0; }
button.info { flex: none; width: 24px; height: 24px; padding: 0; border: 1px solid var(--rule); border-radius: 50%; background: var(--surface-2); cursor: pointer; font-size: 12px; font-style: italic; font-family: Georgia, serif; position: relative; }
button.info::after { content: ""; position: absolute; inset: -9px; }
button.info[aria-expanded="true"] { background: var(--ds-gold); border-color: var(--ds-gold); color: var(--ds-on-gold); }
.foot { margin: 14px 0 0; color: var(--ink-2); font-size: 13px; max-width: 90ch; }
.foot.info-text { margin: 0 0 14px; }

.facts { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: var(--ds-gap); margin: 0; }
.facts > div { min-width: 0; padding: 14px 16px; border-radius: var(--ds-radius-m); background: var(--surface-2); }
.facts dt { color: var(--ink-2); font-size: 13px; }
.facts dd { margin: 2px 0 0; font-size: 22px; font-weight: 600; letter-spacing: -0.015em; }
.facts small { display: block; color: var(--ink-2); font-size: 12px; font-weight: 400; letter-spacing: 0; }

.sheet-head { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 10px; }
.sheet-head h2 { margin: 0; flex: 1; }
.plot-title { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 18px; margin: 14px 0 2px; font-size: 13px; color: var(--ink-2); }
.plot-title b { color: var(--ink); font-weight: 600; font-size: 14px; }
.key { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }
.key i { width: 14px; height: 0; border-top: 2px solid currentColor; }
.key span { color: var(--ink); }
.s-ink { color: var(--ink); stroke: var(--ink); }
.s-outdoor { color: var(--ink-2); stroke: var(--ink-2); }
.s-pv { color: var(--c-pv); stroke: var(--c-pv); }
.s-return { color: var(--c-return); stroke: var(--c-return); }
.s-store { color: var(--c-store); stroke: var(--c-store); }
.s-faint { color: color-mix(in srgb, var(--ink) 30%, transparent); stroke: color-mix(in srgb, var(--ink) 17%, transparent); }
.s-p1 { color: var(--p1); stroke: var(--p1); } .s-p2 { color: var(--p2); stroke: var(--p2); }
.s-p3 { color: var(--p3); stroke: var(--p3); } .s-p4 { color: var(--p4); stroke: var(--p4); }
.s-p5 { color: var(--p5); stroke: var(--p5); } .s-p6 { color: var(--p6); stroke: var(--p6); }
.s-p7 { color: var(--p7); stroke: var(--p7); }
.k-pv { background: var(--c-pv); } .k-warn { background: var(--c-warn); }
.plots, .money-read { position: relative; touch-action: pan-y; }
.plots.loading svg { opacity: 0.45; }
.plots svg { display: block; width: 100%; overflow: visible; }
.plots .grid { stroke: var(--rule); stroke-width: 1; }
.plots .axis { stroke: color-mix(in srgb, var(--ink) 35%, transparent); stroke-width: 1; }
.plots .tick { fill: var(--ink-3); font-size: 11px; font-variant-numeric: tabular-nums; }
.plots .line { fill: none; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
.plots .line.thin { stroke-width: 1.5; }
.plots .line.dash { stroke-dasharray: 5 4; }
.key i.dash, .tip .line.dash i { border-top-style: dashed; }
.plots .fillarea { fill: currentColor; stroke: none; opacity: 0.16; }
.cross { position: absolute; top: 0; bottom: 22px; width: 1px; background: var(--ink); opacity: 0.5; pointer-events: none; display: none; }
.tip { position: absolute; top: 4px; z-index: 2; min-width: 190px; padding: 10px 12px; border: 1px solid var(--rule); border-radius: var(--ds-radius-s); background: var(--ds-surface-3); box-shadow: var(--ds-shadow); font-size: 13px; pointer-events: none; display: none; }
.tip .when { color: var(--ink-2); margin-bottom: 6px; }
.tip .line { display: flex; align-items: center; gap: 8px; }
.tip .line i { width: 12px; border-top: 2px solid currentColor; }
.tip .line b { margin-left: auto; padding-left: 14px; color: var(--ink); font-weight: 600; font-variant-numeric: tabular-nums; }
.tip .line span { color: var(--ink-2); }
.empty { padding: 20px 0; color: var(--ink-2); }
.meter { height: 12px; margin: 10px 0 16px; border-radius: var(--ds-pill); background: var(--surface-2); overflow: hidden; }
.meter > i { display: block; height: 100%; border-radius: inherit; background: var(--ds-gold); }
.money-plot svg { display: block; width: 100%; overflow: visible; }
.money-plot .grid { stroke: var(--rule); stroke-width: 1; }
.money-plot .tick { fill: var(--ink-3); font-size: 11px; font-variant-numeric: tabular-nums; }
.money-plot .kum { fill: none; stroke: var(--c-pv); stroke-width: 2.2; stroke-linejoin: round; }
.money-plot .area { fill: color-mix(in srgb, var(--c-pv) 18%, transparent); }
.money-plot .ziel { stroke: var(--ink-2); stroke-width: 1.2; stroke-dasharray: 5 4; }
.money-plot .prog { fill: none; stroke: var(--c-pv); stroke-width: 1.8; stroke-dasharray: 6 5; }
.money-plot .label { fill: var(--ink-2); font-size: 12px; }
.money-plot .dot { fill: var(--c-pv); }
.years { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; font-size: 14px; }
.years th, .years td { padding: 8px 6px; text-align: right; border-bottom: 1px solid var(--rule); white-space: nowrap; }
.years th:first-child, .years td:first-child { text-align: left; }
.years th { color: var(--ink-2); font-weight: 600; font-size: 12px; }
.years-wrap { overflow-x: auto; }
.money-plot .nj { fill: var(--c-pv); }
.money-plot .vj { fill: color-mix(in srgb, var(--ink) 30%, transparent); }
.money-plot .key { display: inline-flex; align-items: center; gap: 6px; }
.money-plot .key::before { content: ""; width: 10px; height: 10px; border-radius: 2px; }
.money-plot .key.nj::before { background: var(--c-pv); }
.money-plot .key.vj::before { background: color-mix(in srgb, var(--ink) 30%, transparent); }
table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
th, td { padding: 8px 10px 8px 0; text-align: right; border-top: 1px solid var(--rule); white-space: nowrap; }
th { color: var(--ink-2); font-weight: 400; border-top: 0; }
th:first-child, td:first-child { text-align: left; }

.find { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 28px; }
.find h3 { margin: 0 0 6px; color: var(--ink-2); font-weight: 600; }
.fitem { padding: 12px 0; border-top: 1px solid var(--rule); }
.fitem b { font-weight: 600; }
.fitem p { margin: 3px 0 0; font-size: 14px; max-width: 46ch; color: var(--ink-2); }
.fitem .none { margin: 0; }
.find > div:first-child .fitem b { color: var(--ds-warn); }

/* ---- Kacheln je Optimierer ---- */
.tiles { display: grid; gap: 16px; }
.tile-group h3 { margin: 0 0 6px; font-size: 13px; font-weight: 600; color: var(--ink-2); }
.tile-row { display: grid; grid-template-columns: repeat(auto-fill, minmax(64px, 1fr)); gap: 6px; }
.tile {
  --sel: transparent;
  position: relative; display: flex; flex-direction: column; justify-content: space-between; align-items: flex-start;
  aspect-ratio: 4 / 5; padding: 6px 7px; overflow: hidden; cursor: pointer; text-align: left;
  border: 1px solid var(--rule); border-radius: 10px;
  /* Zellen eines Moduls angedeutet: dunkles Blau unter der Füllung */
  background: linear-gradient(180deg, color-mix(in srgb, #2d3f5c 55%, var(--surface-2)), color-mix(in srgb, #1b2638 45%, var(--surface-2)));
}
:host([hell]) .tile { background: linear-gradient(180deg, #e8edf4, #d9e1ec); }
.tile .fill { position: absolute; left: 0; right: 0; bottom: 0; height: 0; background: color-mix(in srgb, var(--c-pv) 38%, transparent); transition: height 0.4s var(--ds-ease); }
.tile span, .tile b { position: relative; }
.tile span { font-size: 12px; color: var(--ink-2); }
.tile b { font-size: 14px; font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; }
.tile.low { border-color: var(--c-warn); }
.tile.off { border: 1px dashed var(--c-warn); }
.tile[aria-pressed="true"] { border-color: var(--sel); box-shadow: inset 0 0 0 2px var(--sel); }
.tile:hover { border-color: var(--ink-2); }
.tile-grid { display: grid; gap: 6px; justify-content: start;
  grid-template-columns: repeat(var(--cols), minmax(0, 76px)); grid-template-rows: repeat(var(--rows), auto); }
.tile-grid .tile { container-type: inline-size; padding: 5px 6px; }
.tile-grid .cell { aspect-ratio: 4 / 5; border-radius: 10px; visibility: hidden; pointer-events: none; }
.tile-grid.arranging .cell { visibility: visible; border: 1px dashed var(--rule); }
.tile-grid.arranging .tile { cursor: grab; touch-action: none; user-select: none; -webkit-user-select: none; }
.tile-grid .tile.dragging { z-index: 3; cursor: grabbing; box-shadow: var(--ds-shadow); }
.tile-grid .drop { z-index: 2; border: 2px solid var(--accent); border-radius: 10px; pointer-events: none; }
.tile.striped::before, .tile-key i { background: hsl(calc(200 + var(--si, 0) * 100) 55% 55%); }
.tile.striped::before { content: ""; position: absolute; left: 0; right: 0; top: 0; height: 3px; }
.tile-key { display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 10px 0 0; color: var(--ink-2); font-size: 13px; }
.tile-key span { display: inline-flex; align-items: center; gap: 6px; }
.tile-key i { width: 14px; height: 3px; }
.arrange-note { margin: 0 0 10px; color: var(--ink-2); font-size: 13px; max-width: 40em; }
.tiles.past .tile .fill { transition: none; }
.tile .u { font-size: inherit; }
@container (max-width: 46px) { .tile span, .tile b { font-size: 10px; } }
@container (max-width: 30px) { .tile .u { display: none; } }
.daybar { margin-top: 14px; padding: 8px 10px 4px; border-radius: var(--ds-radius-s); background: var(--surface-2); cursor: ew-resize; touch-action: pan-y; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
.day-read { display: flex; align-items: baseline; gap: 8px; min-height: 20px; color: var(--ink-2); font-size: 13px; }
.day-read b { color: var(--ds-gold-text); font-weight: 600; font-variant-numeric: tabular-nums; }
.day-read small { margin-left: auto; font-size: 12px; text-align: right; }
.day-plot { height: 70px; }
.day-plot svg { display: block; overflow: visible; }
.day-plot .area { fill: var(--c-pv); opacity: 0.24; }
.day-plot .line { fill: none; stroke: var(--c-pv); stroke-width: 1.5; stroke-linejoin: round; }
.day-plot .grid { stroke: var(--rule); stroke-width: 1; }
.day-plot .axis { stroke: color-mix(in srgb, var(--ink) 35%, transparent); stroke-width: 1; }
.day-plot .tick { fill: var(--ink-3); font-size: 11px; font-variant-numeric: tabular-nums; }
.day-plot .now { fill: var(--c-pv); }
.day-plot .cursor line { stroke: var(--ink); stroke-width: 1.5; }
.day-plot .cursor circle { fill: var(--surface); stroke: var(--ink); stroke-width: 2; }
.pick { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; margin: 6px 0 4px; }
.pick small { color: var(--ink-2); font-size: 13px; }
.chips { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.chip-head { margin: 0 2px 0 6px; color: var(--ink-2); font-size: 13px; }
.chip { display: inline-flex; align-items: center; gap: 6px; min-height: 30px; padding: 0 11px; border: 1px solid var(--rule); border-radius: var(--ds-pill); background: transparent; cursor: pointer; font-size: 13px; font-variant-numeric: tabular-nums; }
.chip[aria-pressed="true"] { border-color: var(--ink-2); background: var(--surface-2); }
.chip i { width: 10px; height: 10px; border-radius: 3px; background: color-mix(in srgb, var(--ink) 18%, transparent); }
.chips .plain { min-height: 30px; }
.cmp { overflow-x: auto; }
.cmp table { min-width: 720px; }
.rank-head { margin: 16px 0 2px; color: var(--ink-2); font-size: 13px; }
.prank { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(var(--rows, 1), auto); grid-auto-flow: column; gap: 0 40px; }
.prow { display: grid; grid-template-columns: 44px minmax(0, 1fr) 76px 50px; align-items: center; gap: 10px; padding: 7px 0; border-top: 1px solid var(--rule); }
.prow b { font-weight: 600; text-align: right; font-variant-numeric: tabular-nums; }
.prow small { color: var(--ink-2); text-align: right; font-variant-numeric: tabular-nums; }
.prow.weak small { color: var(--ds-warn); }
.rank-bar { height: 12px; }
.rank-bar i { display: block; height: 100%; min-width: 3px; border-radius: var(--ds-pill); }

/* während ein anderer Tag lädt, stehen die alten Tageswerte blass da */
.by-day { transition: opacity 0.2s; }
:host([day-busy]) .by-day { opacity: 0.45; }

/* ---- Hausbild ---- */
.lage { container-type: inline-size; }
.lage.mit-haus { position: relative; padding: 0; overflow: hidden; }
.lage.mit-haus .headline { position: absolute; width: 1px; height: 1px; margin: 0; overflow: hidden; clip-path: inset(50%); }
.lage.mit-haus .lage-text { padding: 0 18px 18px; }
.lage.mit-haus .reason:empty { display: none; }
.haus { position: relative; padding: 14px 10px 14px; }
.haus::before { content: ""; position: absolute; left: 50%; top: 8%; width: min(100%, 620px); aspect-ratio: 1; transform: translateX(-50%); background: radial-gradient(closest-side, var(--ds-gold-soft), transparent); transition: opacity .8s; }
.haus.nacht::before { opacity: 0; }
.haus-zahl { position: absolute; z-index: 2; left: 10px; top: 10px; padding: 8px; border: 0; border-radius: var(--ds-radius-s); background: none; text-align: left; cursor: pointer; color: var(--ink-2); font-size: 15px; line-height: 1.35; }
.haus-zahl b { display: block; margin-bottom: 8px; color: var(--ink); font-size: 46px; line-height: 1; font-weight: 600; letter-spacing: -0.03em; font-variant-numeric: tabular-nums; white-space: nowrap; }
.haus-zahl b small { margin-left: 6px; color: var(--ink-2); font-size: 22px; letter-spacing: 0; }
.haus-zahl span { display: block; }
.haus-zahl em { color: var(--ds-gold-text); font-style: normal; font-weight: 600; }
.haus-bild { position: relative; width: 104%; max-width: 600px; aspect-ratio: 1; margin: 76px 0 0 50%; transform: translateX(-50%); }
.haus-bild img { position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; transition: opacity .8s; }
.haus-bild img.da { opacity: 1; }
.haus-linien { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
.haus-linien path { fill: none; stroke: var(--ds-gold); stroke-width: 1.5; }
.haus-linien circle { fill: var(--ds-gold); }
.haus-linien circle.hof { opacity: .25; }
.haus-linien .ruht { opacity: .45; }
.haus-schild { min-width: 0; display: flex; flex-direction: column; gap: 3px; padding: 9px 11px 10px; border: 1px solid var(--ds-line); border-radius: var(--ds-radius-m); background: color-mix(in srgb, var(--ds-surface-2) 92%, transparent); text-align: left; line-height: 1.2; font-size: 13px; color: var(--ink-2); }
button.haus-schild { cursor: pointer; }
.haus-schild .name { display: flex; align-items: center; gap: 6px; }
.haus-schild .name svg { flex: none; color: var(--ds-gold-text); }
.haus-schild b { color: var(--ink); font-size: 20px; font-weight: 600; letter-spacing: -0.01em; font-variant-numeric: tabular-nums; white-space: nowrap; }
.haus-schild .akku-stand { display: block; height: 4px; margin-top: 3px; border-radius: 2px; background: var(--ds-surface-3); overflow: hidden; }
.haus-schild .akku-stand i { display: block; height: 100%; border-radius: 2px; background: var(--ds-gold); }
.haus > .haus-schild { position: absolute; z-index: 2; right: 10px; top: 14px; min-width: 122px; }
.haus-reihe { position: relative; z-index: 2; display: grid; grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr); gap: 7px; margin-top: -8px; }
.haus-wahl { display: block; margin: 10px 8px 0; font-size: 14px; }
@container (min-width: 640px) {
  .haus { padding: 24px; }
  .haus-zahl { left: 20px; top: 20px; font-size: 18px; }
  .haus-zahl b { font-size: 68px; }
  .haus-zahl b small { font-size: 30px; }
  .haus-bild { margin-top: 16px; }
  .haus > .haus-schild { right: 28px; top: 30px; min-width: 164px; }
  .haus-reihe { max-width: 760px; margin: -20px auto 0; gap: 60px; }
  .haus-schild { padding: 12px 16px 13px; font-size: 14px; }
  .haus-schild b { font-size: 24px; }
  .lage.mit-haus .lage-text { padding: 0 28px 24px; }
}

/* ---- Export ---- */
dialog { width: min(460px, calc(100vw - 32px)); padding: 22px 24px 20px; border: 1px solid var(--rule); border-radius: var(--radius); background: var(--surface); color: var(--ink); box-shadow: var(--ds-shadow); }
dialog::backdrop { background: rgba(0, 0, 0, 0.45); -webkit-backdrop-filter: blur(4px); backdrop-filter: blur(4px); }
dialog h2 { margin-bottom: 8px; font-size: 19px; }
dialog p { margin: 0 0 14px; color: var(--ink-2); font-size: 14px; }
dialog fieldset { margin: 0 0 16px; padding: 0; border: 0; display: grid; gap: 4px; }
dialog legend { padding: 0; margin-bottom: 6px; font-size: 14px; font-weight: 600; }
dialog label { display: grid; grid-template-columns: 18px minmax(0, 1fr); gap: 10px; align-items: start; padding: 7px 0; cursor: pointer; }
dialog input[type="radio"] { width: 18px; height: 18px; margin: 2px 0 0; accent-color: var(--ds-gold); }
.opt { display: flex; flex-wrap: wrap; gap: 0 10px; }
.opt .sub { color: var(--ink-2); }
.dlg-status { min-height: 1.45em; color: var(--ink); }
.dlg-status.error { color: var(--c-warn); }
.dlg-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 10px; }

@media (max-width: 900px) {
  .find { grid-template-columns: minmax(0, 1fr); gap: 18px; }
  .prank { grid-template-columns: minmax(0, 1fr); grid-template-rows: none; grid-auto-flow: row; }
}
@media (max-width: 600px) {
  main { padding: 12px 12px 20px; }
  section { padding: 16px 14px; }
  .bar { padding: calc(4px + var(--oben)) 8px 6px; }
  .bar h1 { font-size: 18px; }
  .headline { font-size: 23px; }
  .facts { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .facts > div { padding: 12px 14px; }
  .facts dd { font-size: 19px; }
  .tile-grid { gap: 4px; }
  .tile-grid .tile { padding: 3px 4px; }
  .day-label { min-width: 5.5em; }
}
@media (prefers-reduced-motion: reduce) { .by-day, .tile .fill, .nav button, .haus::before, .haus-bild img { transition: none; } }
`;

/* ------------------------------------------------------------------ Panel */

export class SolarPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._scrollBis = 0; // bis dahin wird gescrollt und nichts neu gezeichnet
    this._cfg = null; // { version, entities, settings }
    this._day = null; // gezeigter Tag als Mitternacht, null für heute
    this._firstDay = null; // erster Tag mit Daten, null solange unbekannt
    this._tab = tabFromQuery(location.search) || this._savedTab() || "now";
  }

  set hass(hass) {
    const alt = this._hass;
    this._hass = hass;
    this.toggleAttribute("hell", hass?.themes?.darkMode === false);
    if (!this._built) this._build();
    if (this._menu) this._menu.hass = hass;
    this._loadConfig();
    // Home Assistant meldet jede Änderung im ganzen Haus, oft mehrmals je Sekunde
    if (this._betrifftSolar(alt, hass)) this._queueRender();
  }

  _betrifftSolar(alt, neu) {
    if (!alt?.states || !neu?.states || !this._cfg || !this._pvLayout) return true;
    if (this._idsAus?.[0] !== this._cfg || this._idsAus?.[1] !== this._pvLayout) {
      this._idsAus = [this._cfg, this._pvLayout];
      this._ids = [...entitaetenIn(this._cfg, this._pvLayout), "sun.sun"];
    }
    return this._ids.some((id) => alt.states[id] !== neu.states[id]);
  }

  set narrow(value) {
    this._narrow = value;
    if (this._menu) this._menu.narrow = value;
  }

  connectedCallback() {
    this._clock = setInterval(() => this._queueRender(), 30000);
    // Während des Scrollens ruht die Anzeige; danach wird einmal mit den neuesten Werten gezeichnet
    this._onScroll ??= () => {
      this._scrollBis = Date.now() + SCROLL_RUHE_MS;
      this._queueRender();
    };
    window.addEventListener("scroll", this._onScroll, { capture: true, passive: true });
    // ein früherer Tag ändert sich nicht mehr; nachgeladen wird nur heute
    this._refresh = setInterval(() => { if (this._day === null && this._cfg) this._loadPv(); }, 5 * 60000);
  }

  disconnectedCallback() {
    clearInterval(this._clock);
    clearInterval(this._refresh);
    window.removeEventListener("scroll", this._onScroll, { capture: true });
    clearTimeout(this._spaeter);
    this._spaeter = null;
    this._resize?.disconnect();
    this._resizeHaus?.disconnect();
  }

  _savedTab() {
    try {
      return localStorage.getItem("solar-tab");
    } catch (_err) {
      return null;
    }
  }

  /* ------------------------------------------------------- Verbindung */

  async _loadConfig() {
    if (this._cfgAsked || !this._hass?.callWS) return;
    this._cfgAsked = true;
    try {
      this._cfg = await this._hass.callWS({ type: `${DOMAIN}/config` });
    } catch (err) {
      this._cfgAsked = false;
      this._fail(`Solar antwortet nicht: ${err?.message || err}`);
      return;
    }
    this._snap = this._cfg; // entities und settings wie im Energy Hub
    await this._loadPv(true);
  }

  async _call(type, data = {}) {
    try {
      await this._hass.callWS({ type: `${DOMAIN}/${type}`, ...data });
    } catch (err) {
      this._fail(`Das hat nicht geklappt: ${err?.message || err}`);
    }
  }

  _fail(text) {
    this.$.vFault.textContent = text;
    this.$.vFault.hidden = false;
  }

  _navigate(event) {
    event.preventDefault();
    history.pushState(null, "", event.currentTarget.getAttribute("href"));
    window.dispatchEvent(new CustomEvent("location-changed", { bubbles: true, composed: true }));
  }

  /* ------------------------------------------------------------ Aufbau */

  _build() {
    this._built = true;
    const root = this.shadowRoot;
    const settingsHref = `/config/integrations/integration/${DOMAIN}`;
    const nav = (e) => this._navigate(e);
    this.$ = {};
    const $ = this.$;
    this._menu = document.createElement("ha-menu-button");

    const daypick = this._buildDaypick();
    const gear = h("a", { class: "settings", href: settingsHref, onclick: nav, title: "Einstellungen", "aria-label": "Einstellungen" });
    gear.innerHTML = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M5 7h9M18 7h1M5 17h1M10 17h9"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></svg>';

    this._buildPv(settingsHref, nav);

    // Reiterleiste: schwebende Glasleiste unten, der gewählte Reiter als goldene Pille mit Namen
    $.tabs = {};
    for (const [key, label] of TABS) {
      const btn = h("button", { role: "tab", "aria-selected": "false", "aria-label": label, onclick: () => this._showTab(key) });
      btn.innerHTML = `${navIcon(key)}<span>${label}</span>`;
      $.tabs[key] = btn;
    }
    const tablist = h("nav", {
      class: "nav", role: "tablist", "aria-label": "Bereiche",
      onkeydown: (e) => {
        const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (!step) return;
        const keys = TABS.map(([key]) => key);
        const next = keys[(keys.indexOf(this._tab) + step + keys.length) % keys.length];
        this._showTab(next);
        $.tabs[next].focus();
      },
    }, Object.values($.tabs));

    root.append(
      h("style", {}, STYLE),
      h("header", { class: "bar" }, this._menu, h("h1", {}, "Solar"), daypick, gear),
      $.panes.now, $.panes.history, $.panes.compare, $.panes.analysis, $.panes.money,
      tablist,
      this._buildExportDialog(),
    );

    this._resize = new ResizeObserver(() => {
      this._drawPv();
      this._drawPvDay();
    });
    this._resize.observe($.vPlots);
    this._resizeHaus = new ResizeObserver(() => this._drawHausLinien());
    this._resizeHaus.observe($.vHaus);
    this._resize.observe($.vDay);
    this._renderDay();
    this._showTab(this._tab);
  }

  /** Gezeigter Tag: Pfeile, Tag, „Heute“. Auch die Karte fürs Dashboard (solar-karten.js) benutzt ihn. */
  _buildDaypick() {
    const $ = this.$;
    const chevron = (d) => s("svg", { viewBox: "0 0 24 24", width: 22, height: 22, "aria-hidden": "true" }, s("path", { d }));
    $.dayPrev = h("button", { class: "day-step", "aria-label": "Tag davor", title: "Tag davor", onclick: () => this._stepDay(-1) },
      chevron("M15.41 16.58 10.83 12l4.58-4.59L14 6l-6 6 6 6z"));
    $.dayNext = h("button", { class: "day-step", "aria-label": "Tag danach", title: "Tag danach", onclick: () => this._stepDay(1) },
      chevron("M8.59 16.58 13.17 12 8.59 7.41 10 6l6 6-6 6z"));
    $.dayLabel = h("b", {});
    $.dayRel = h("small", {});
    $.dayToday = h("button", { class: "day-today", onclick: () => this._setDay(null) }, "Heute");
    return h("div", { class: "daypick", role: "group", "aria-label": "Gezeigter Tag" },
      $.dayPrev, h("div", { class: "day-label", "aria-live": "polite" }, $.dayLabel, $.dayRel), $.dayNext, $.dayToday);
  }

  _queueRender() {
    if (this._raf || this._spaeter) return;
    const rest = this._scrollBis - Date.now();
    if (rest > 0) {
      this._spaeter = setTimeout(() => {
        this._spaeter = null;
        this._queueRender();
      }, rest);
      return;
    }
    this._raf = requestAnimationFrame(() => {
      this._raf = null;
      this._renderDay();
      this._renderPv();
    });
  }

  /* ------------------------------------------------------------- Tage */

  _renderDay() {
    const $ = this.$;
    if (!$?.dayLabel) return;
    const now = Date.now();
    const key = `${this._day}|${midnightOf(now)}|${this._firstDay}`;
    if (key === this._dayKey) return;
    this._dayKey = key;
    const navi = dayNav(this._day, this._firstDay, now);
    const short = new Intl.DateTimeFormat("de-DE", { weekday: "short", day: "numeric", month: "numeric" })
      .format(new Date(this._day ?? now));
    $.dayLabel.textContent = navi.today ? "Heute" : navi.rel === "Gestern" ? "Gestern" : short;
    $.dayRel.textContent = navi.today ? short : navi.rel;
    $.dayLabel.parentElement.title = navi.label;
    $.dayPrev.disabled = !navi.prev;
    $.dayNext.disabled = !navi.next;
    $.dayToday.disabled = navi.today;
    $.vRankHead.textContent = `Paneele ${dayWord(this._day ?? now, now)}`;
  }

  /** Zeigt einen anderen Tag, null ist heute. Live-Werte bleiben live; Tageswerte und Verläufe folgen dem Tag. */
  _setDay(day) {
    const next = day === null || day >= midnightOf(Date.now()) ? null : midnightOf(day);
    if (next === this._day) return;
    this._day = next;
    this._pvWeek = null;
    this._pvScrubEnd();
    this._renderDay();
    // kurz warten, damit schnelles Weiterklicken nicht jeden Tag einzeln lädt
    this.toggleAttribute("day-busy", true);
    clearTimeout(this._dayTimer);
    this._dayTimer = setTimeout(() => {
      this._dayTimer = null;
      this._track(this._loadPv());
    }, 250);
    if (next !== null) this._loadFirstDay();
  }

  _stepDay(k) {
    this._setDay(shiftDay(this._day ?? Date.now(), k));
  }

  /** Hält die Tageswerte blass, bis alle Ladevorgänge für den Tag fertig sind. */
  async _track(promise) {
    this._busy = (this._busy || 0) + 1;
    this.toggleAttribute("day-busy", true);
    try {
      await promise;
    } finally {
      this._busy -= 1;
      if (!this._busy && !this._dayTimer) this.removeAttribute("day-busy");
    }
  }

  /**
   * Erster Tag mit Daten, damit „Tag davor“ dort endet. Gefragt wird die Langzeitstatistik einiger Sensoren,
   * erst je Monat, dann je Tag im ersten Monat; einmal, beim ersten Schritt zurück.
   * Ohne Statistik gelten die zehn Tage, die der Recorder von sich aus aufhebt.
   */
  async _loadFirstDay() {
    if (this._firstAsked || !this._cfg || !this._hass?.callWS) return;
    this._firstAsked = true;
    const cfg = this._cfg.entities;
    const tigo = this._pvLayout?.panels?.[0]?.entities?.power;
    const ids = [...new Set([...FIRST_DAY_KEYS.map((key) => cfg[key]), tigo].filter(Boolean))].slice(0, 4);
    const earliest = async (t0, t1, period) => {
      try {
        const stats = await this._hass.callWS({
          type: "recorder/statistics_during_period", start_time: new Date(t0).toISOString(),
          end_time: new Date(t1).toISOString(), statistic_ids: ids, period, types: ["mean", "change"],
        }) || {};
        return Math.min(...ids.map((id) => (stats[id]?.length ? new Date(stats[id][0].start).getTime() : Infinity)));
      } catch (_err) {
        return Infinity;
      }
    };
    const now = Date.now();
    let first = Infinity;
    if (ids.length) {
      const month = await earliest(new Date(2000, 0, 1).getTime(), now, "month");
      if (month < Infinity) {
        const day = await earliest(month - 2 * 86400e3, Math.min(now, month + 35 * 86400e3), "day");
        first = day < Infinity ? day : month;
      }
    }
    this._firstDay = first < Infinity ? midnightOf(first) : shiftDay(now, -10);
    this._renderDay();
  }

  /* ---------------------------------------------------------- Reiter */

  _showTab(name) {
    const $ = this.$;
    this._tab = $.panes[name] ? name : "now";
    try {
      localStorage.setItem("solar-tab", this._tab);
    } catch (_err) {
      // ohne Speicher merkt sich das Panel den Reiter nur bis zum Neuladen
    }
    for (const [key, pane] of Object.entries($.panes)) pane.hidden = key !== this._tab;
    for (const [key, btn] of Object.entries($.tabs)) {
      btn.setAttribute("aria-selected", String(key === this._tab));
      btn.tabIndex = key === this._tab ? 0 : -1;
    }
    // Adresse mitführen, damit ein Lesezeichen oder die Gesamtübersicht direkt hierher springt
    const url = new URL(location.href);
    if (url.searchParams.get("tab") !== this._tab) {
      url.searchParams.set("tab", this._tab);
      history.replaceState(history.state, "", url);
    }
    this._renderPv();
    if (this._tab === "now") this._drawPvDay();
    if (this._tab === "history") this._drawPv();
    if (this._tab === "analysis") this._renderPvFindings();
    if (this._tab === "money") this._loadErtrag();
    window.scrollTo?.({ top: 0 });
  }

  /* --------------------------------------------------- Statistik, Verlauf */

  /**
   * Statistik als Zeilen [[Beginn, Wert, Dauer]] je Sensor; type ist "mean" oder "change".
   * Home Assistant löscht die 5-Minuten-Werte zusammen mit dem Verlauf (von sich aus nach zehn Tagen),
   * die Stundenwerte bleiben. Fehlen 5-Minuten-Werte am Anfang des Fensters, springen davor ganze Stunden ein.
   */
  async _statRows(ids, t0, t1, period, type) {
    const fetch = async (list, p) => {
      try {
        return await this._hass.callWS({
          type: "recorder/statistics_during_period", start_time: new Date(t0).toISOString(),
          end_time: new Date(t1).toISOString(), statistic_ids: list, period: p, types: [type],
        }) || {};
      } catch (_err) {
        return {};
      }
    };
    const rows = (list, dur) => (list || []).filter((r) => isNum(r[type])).map((r) => [new Date(r.start).getTime(), r[type], dur]);
    const fine = await fetch(ids, period);
    const out = {};
    for (const id of ids) out[id] = rows(fine[id], period === "5minute" ? 300e3 : 3600e3);
    if (period !== "5minute") return out;
    const firstAt = (id) => out[id][0]?.[0] ?? Infinity;
    const late = ids.filter((id) => firstAt(id) > t0 + 3600e3);
    if (!late.length) return out;
    const coarse = await fetch(late, "hour");
    for (const id of late) {
      const until = Math.min(firstAt(id), t1);
      out[id] = [...rows(coarse[id], 3600e3).filter(([t]) => t + 3600e3 <= until), ...out[id]];
    }
    return out;
  }

  /** Zahlenreihen aus der Statistik von Home Assistant, ersatzweise aus dem Verlauf. */
  async _grids(ids, t0, t1, step, n, period) {
    const out = {};
    if (!ids.length) return out;
    const stats = await this._statRows(ids, t0, t1, period, "mean");
    for (const id of ids) {
      out[id] = stats[id].length
        ? rowsToGrid(stats[id], t0, step, n)
        : stepSeries(await this._history(id, t0, t1), t0, step, n, Math.min(t1, Date.now()));
    }
    return out;
  }

  async _history(id, t0, t1) {
    let hist;
    try {
      hist = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: new Date(t0).toISOString(), end_time: new Date(t1).toISOString(),
        entity_ids: [id], minimal_response: true, no_attributes: true, significant_changes_only: false,
      });
    } catch (_err) {
      return []; // ohne Verlauf (Integration „history“ fehlt) bleibt die Reihe leer
    }
    return (hist?.[id] || []).map((r) => [((r.lu ?? r.lc) || 0) * 1000, r.s]);
  }

  _powerFactor(id) {
    const unit = String(this._hass?.states?.[id]?.attributes?.unit_of_measurement || "").toLowerCase();
    return { kw: 1000, mw: 1e6 }[unit] || 1;
  }

  _state(key) {
    const id = this._cfg?.entities?.[key];
    return id ? this._hass?.states?.[id] : undefined;
  }

  /** Tageswerte der Zähler (Erzeugung, Hausverbrauch, Bezug, Einspeisung) an einem früheren Tag, in kWh. */
  async _pvCounters(day) {
    const cfg = this._cfg.entities;
    const from = (menge) => this._cfg.herkunft?.find((z) => z.menge === menge)?.entity;
    const ids = {
      pv: from("erzeugung") || cfg.ent_pv_energy_total || cfg.ent_pv_energy_today,
      load: cfg.ent_load_energy_total || cfg.ent_load_energy_today,
      imp: from("netzbezug") || cfg.ent_import_energy_total || cfg.ent_import_energy_today,
      exp: from("einspeisung") || cfg.ent_export_energy_total || cfg.ent_export_energy_today,
    };
    const list = [...new Set(Object.values(ids).filter(Boolean))];
    if (!list.length) return {};
    let stats = {};
    try {
      stats = await this._hass.callWS({
        type: "recorder/statistics_during_period", start_time: new Date(day).toISOString(),
        end_time: new Date(shiftDay(day, 1)).toISOString(), statistic_ids: list, period: "day", types: ["change"],
      }) || {};
    } catch (_err) {
      return {};
    }
    const out = {};
    for (const [key, id] of Object.entries(ids)) {
      const row = id ? stats[id]?.find((r) => isNum(r.change)) : null;
      if (!row) continue;
      const unit = String(this._hass.states?.[id]?.attributes?.unit_of_measurement || "").toLowerCase();
      out[key] = row.change * ({ wh: 0.001, mwh: 1000 }[unit] || 1);
    }
    return out;
  }

  /** Aussagen in drei Spalten: fällt auf, läuft gut, zur Einordnung. */
  _findingsNodes(list, foot) {
    if (!list.length) {
      return [h("p", { class: "empty" },
        "Für eine Auswertung liegen noch zu wenige Daten vor. Sie füllt sich, sobald die Sensoren ein paar Tage aufgezeichnet haben.")];
    }
    const groups = [["warn", "Fällt auf"], ["good", "Läuft gut"], ["info", "Zur Einordnung"]];
    return [
      h("div", { class: "find" }, groups.map(([tone, title]) => {
        const items = list.filter((f) => f.tone === tone);
        return h("div", {},
          h("h3", {}, title),
          items.length
            ? items.map((f) => h("div", { class: "fitem" }, h("b", {}, f.title), h("p", {}, f.text)))
            : h("div", { class: "fitem" }, h("p", { class: "none" }, tone === "warn" ? "Nichts Auffälliges." : "Noch nichts.")));
      })),
      h("p", { class: "foot" }, foot),
    ];
  }

  /**
   * Mehrere Diagramme untereinander auf gemeinsamer Zeitachse, mit Fadenkreuz.
   * g: { t0, t1, n, step }; plots: [{ title, note, height, zero, lo, hi, series: [{ vals, cls, kind, thin, name, value }] }]
   * tipLines(i) liefert die Zeilen der Ablesung für Raster i.
   */
  _stack(host, g, plots, tipLines) {
    const W = Math.floor(host.clientWidth);
    if (W < 120) return;
    const narrow = W < 520;
    const M = { l: narrow ? 40 : 52, r: 12 };
    const iw = W - M.l - M.r;
    const x = (i) => M.l + ((i + 0.5) / g.n) * iw;
    const xt = (t) => M.l + ((t - g.t0) / (g.n * g.step)) * iw;
    const hours = (g.n * g.step) / 3600e3;
    const every = hours <= 24 ? (narrow ? 6 : 3) : hours <= 48 ? (narrow ? 12 : 6) : 24;
    const xticks = [];
    const d = new Date(g.t0);
    d.setMinutes(0, 0, 0);
    while (d.getTime() <= g.t0 + g.n * g.step) {
      if (d.getTime() >= g.t0 && d.getHours() % every === 0) xticks.push(d.getTime());
      d.setHours(d.getHours() + 1);
    }
    const nodes = [];
    plots.forEach((plot, index) => {
      const lastPlot = index === plots.length - 1;
      const all = plot.series.flatMap((sr) => sr.vals.filter((v) => v !== null));
      let lo = plot.lo ?? Math.min(...all, plot.zero ? 0 : Infinity);
      let hi = plot.hi ?? Math.max(...all, plot.zero ? 0 : -Infinity);
      if (!(hi > lo)) hi = lo + 1;
      if (plot.lo === undefined && plot.hi === undefined) {
        const pad = (hi - lo) * 0.06;
        hi += pad;
        if (lo < 0) lo -= pad;
      }
      const top = 8;
      const ih = plot.height - top - 4;
      const height = plot.height + (lastPlot ? 20 : 0);
      const y = (v) => top + ih - ((v - lo) / (hi - lo)) * ih;
      const svg = s("svg", { width: W, height, viewBox: `0 0 ${W} ${height}`, "aria-hidden": "true" });
      for (const t of xticks) svg.append(s("line", { x1: xt(t), x2: xt(t), y1: top, y2: top + ih, class: "grid" }));
      for (const tick of niceTicks(lo, hi, 3)) {
        svg.append(
          s("line", { x1: M.l, x2: W - M.r, y1: y(tick), y2: y(tick), class: tick === 0 ? "axis" : "grid" }),
          s("text", { x: M.l - 8, y: y(tick) + 4, class: "tick", "text-anchor": "end" }, nf0.format(tick + 0)));
      }
      for (const sr of plot.series) {
        let dstr = "";
        let pen = false;
        let area = "";
        let start = null;
        sr.vals.forEach((v, i) => {
          if (v === null) {
            if (pen && sr.kind === "area") area += `L${x(i - 1).toFixed(1)} ${y(0).toFixed(1)}L${x(start).toFixed(1)} ${y(0).toFixed(1)}Z`;
            pen = false;
            return;
          }
          if (!pen) start = i;
          const point = `${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
          dstr += `${pen ? "L" : "M"}${point}`;
          if (sr.kind === "area") area += `${pen ? "L" : "M"}${point}`;
          pen = true;
        });
        if (pen && sr.kind === "area") area += `L${x(sr.vals.length - 1).toFixed(1)} ${y(0).toFixed(1)}L${x(start).toFixed(1)} ${y(0).toFixed(1)}Z`;
        if (area) svg.append(s("path", { d: area, class: `fillarea ${sr.cls}` }));
        svg.append(s("path", { d: dstr, class: `line ${sr.cls}${sr.thin ? " thin" : ""}${sr.dash ? " dash" : ""}` }));
      }
      if (lastPlot) {
        for (const t of xticks) {
          const date = new Date(t);
          const label = hours > 48 || date.getHours() === 0 ? tfShortDay.format(date) : tfTime.format(date);
          svg.append(s("text", { x: xt(t), y: height - 6, class: "tick", "text-anchor": "middle" }, label));
        }
      }
      nodes.push(h("div", { class: "plot-title" }, h("b", {}, plot.title),
        plot.series.filter((sr) => sr.name).map((sr) => h("span", { class: `key ${sr.cls}` }, h("i", {}),
          h("span", {}, `${sr.name} ${sr.value ?? ""}`))),
        plot.note ? h("span", {}, plot.note) : null), svg);
    });
    const cross = h("div", { class: "cross" });
    const tip = h("div", { class: "tip" });
    host.replaceChildren(...nodes, cross, tip);
    const show = (i) => {
      const when = new Date(g.t0 + (i + 0.5) * g.step);
      cross.style.display = "block";
      cross.style.left = `${x(i)}px`;
      tip.replaceChildren(
        h("div", { class: "when" }, `${tfShortDay.format(when)}, ${tfTime.format(when)} Uhr`),
        ...tipLines(i).map(([cls, name, value]) => h("div", { class: `line ${cls}` }, h("i", {}), h("span", {}, name), h("b", {}, value))));
      tip.style.display = "block";
      const tw = tip.offsetWidth;
      tip.style.left = `${x(i) + 14 + tw > W ? Math.max(0, x(i) - 14 - tw) : x(i) + 14}px`;
    };
    bindReadout(host, {
      g, x, show,
      at: (px) => (px < M.l || px > W - M.r ? null : Math.min(g.n - 1, Math.floor(((px - M.l) / iw) * g.n))),
      tip, hide: () => { cross.style.display = "none"; tip.style.display = "none"; },
    });
  }

  /* ---------------------------------------------------------------- PV */

  _buildPv(settingsHref, nav) {
    const $ = this.$;
    this._pvRange = 24;
    this._pvView = "system";
    this._pvMetric = "power";
    this._pvTileMetric = "power"; // was die Kacheln zeigen: Leistung, Spannung oder Strom
    this._pvSel = new Map(); // Label -> Farbplatz 1 bis PANEL_SLOTS; die Farbe bleibt beim Paneel
    this._pvGrid = {}; // gespeicherte Plätze im Raster {Label: [Zeile, Spalte]}; leer: nach String gruppiert
    this._pvArrange = false;
    $.vHeadline = h("p", { class: "headline", role: "status" }, "Die PV-Daten werden geladen.");
    $.vSub = h("p", { class: "reason" });
    $.vFault = h("p", { class: "note error", hidden: true });
    $.vNote = h("p", { class: "note", hidden: true },
      "Für Solar ist noch nichts hinterlegt. Gebraucht wird mindestens ein Sensor des Wechselrichters oder die Integration tigo_rs485 für die Optimierer. ",
      h("a", { href: settingsHref, onclick: nav }, "Sensoren wählen"));
    $.vTiles = h("div", { class: "tiles" });
    $.vArrangeBtn = h("button", { class: "plain", hidden: true, "aria-pressed": "false",
      onclick: () => this._pvSetArrange(!this._pvArrange) }, "Anordnen");
    $.vResetBtn = h("button", { class: "plain", hidden: true, onclick: () => this._pvResetGrid() }, "Zurücksetzen");
    $.vArrangeNote = h("p", { class: "arrange-note", hidden: true },
      "Ziehe jede Kachel an ihren Platz auf dem Dach. Auf einem belegten Feld tauschen zwei Kacheln. "
      + "Mit der Tastatur: Kachel wählen, dann Pfeiltasten. Gespeichert wird sofort.");
    // Zeitleiste unter den Kacheln: Wischen zeigt die Paneele zu jeder Uhrzeit, Loslassen wieder jetzt
    this._pvScrubAt = null; // Beginn des gezeigten 5-Minuten-Rasters, null: jetzt
    $.vTilesHead = h("h2", {}, "Paneele jetzt");
    $.vTileMetric = segmented("Wert auf den Kacheln", PV_TILE_METRICS.map((m) => [m.key, m.label]), this._pvTileMetric,
      (metric) => this._pvSetTileMetric(metric));
    $.vDayWhen = h("span", {});
    $.vDayValue = h("b", {});
    $.vDayHint = h("small", {}, "wischen zeigt frühere Werte");
    $.vDayPlot = h("div", { class: "day-plot" });
    $.vDay = h("div", {
      class: "daybar by-day", role: "slider", tabindex: "0", hidden: true, "aria-label": "Leistung der Anlage über den Tag",
      onpointerdown: (e) => this._pvDayPointer(e), onpointermove: (e) => this._pvDayPointer(e),
      onpointerup: (e) => this._pvDayRelease(e), onpointercancel: (e) => this._pvDayRelease(e),
      onpointerleave: (e) => this._pvDayRelease(e), onkeydown: (e) => this._pvDayKey(e),
      onblur: () => this._pvScrubEnd(),
    }, h("div", { class: "day-read" }, $.vDayWhen, $.vDayValue, $.vDayHint), $.vDayPlot);
    $.vFacts = h("dl", { class: "facts" });
    $.vViews = segmented("Ansicht", [["system", "Anlage"], ["panels", "Paneele"]], this._pvView, (view) => {
      this._pvView = view;
      this._pvShowPick();
      this._pvLoadMetric().then(() => this._drawPv());
    });
    $.vRanges = segmented("Zeitraum", [[24, "24 h"], [48, "48 h"], [168, "7 Tage"]], this._pvRange, (hours) => {
      this._pvRange = hours;
      if (hours === 168 && !this._pvWeek) this._pvLoadWeek();
      else this._pvLoadMetric().then(() => this._drawPv());
    });
    $.vMetrics = segmented("Messgröße", PV_METRICS.map((m) => [m.key, m.label]), this._pvMetric, (metric) => {
      this._pvMetric = metric;
      this._pvLoadMetric().then(() => this._drawPv());
    });
    $.vChips = h("div", { class: "chips", role: "group", "aria-label": "Paneele im Verlauf" });
    $.vPickNote = h("small", {});
    $.vPick = h("div", { class: "pick", hidden: true }, $.vMetrics, $.vChips, $.vPickNote);
    $.vPlots = h("div", { class: "plots" });
    $.vCompare = h("div", { class: "cmp" });
    $.vCmpNote = h("p", { class: "foot info-text", id: "pv-cmp-info", hidden: true },
      "Die Optimierer messen die Leistung am Modul, der Wechselrichter am Eingang des MPPT. Ein paar Prozent Unterschied sind Verluste in Optimierern und Kabeln und die Messgenauigkeit. Die Spannung der Optimierer ist die Summe ihrer Ausgangsspannungen und sollte nahe an der des MPPT liegen. Die Tageswerte sind aus der Leistung aufsummiert.");
    $.vCmpInfo = h("button", {
      class: "info", "aria-label": "Erklärung zu Wechselrichter und Optimierern", title: "Erklärung",
      "aria-expanded": "false", "aria-controls": "pv-cmp-info",
      onclick: () => {
        const open = $.vCmpNote.hidden;
        $.vCmpNote.hidden = !open;
        $.vCmpInfo.setAttribute("aria-expanded", String(open));
      },
    }, "i");
    $.vRank = h("div", { class: "rank" });
    $.vFind = h("div", {});
    $.vRankHead = h("h2", {}, "Paneele heute");
    $.vExportBtn = h("button", { class: "solid", onclick: () => this._openExport() }, "Export erstellen");
    $.panes = {
      now: h("main", { hidden: true },
        ($.vLage = h("section", { class: "lage" }, $.vHeadline, this._buildHaus(settingsHref, nav),
          $.vLageText = h("div", { class: "lage-text" }, $.vSub, $.vFault, $.vNote))),
        ($.vTilesWrap = h("section", { hidden: true },
          h("div", { class: "sheet-head" }, $.vTilesHead, $.vTileMetric, $.vResetBtn, $.vArrangeBtn),
          $.vArrangeNote, $.vTiles, $.vDay)),
        ($.vFactsSec = h("section", { class: "by-day" }, $.vFacts)),
        ($.vSrcSec = h("section", { hidden: true }, h("h2", {}, "Woher die Werte kommen"), $.vSrc = h("div", {})))),
      history: h("main", { hidden: true },
        ($.vSheet = h("section", { class: "by-day" },
          h("div", { class: "sheet-head" }, h("h2", {}, "Verlauf"), $.vViews, $.vRanges), $.vPick, $.vPlots))),
      compare: h("main", { hidden: true },
        ($.vCmpSec = h("section", { class: "by-day", hidden: true },
          h("div", { class: "head-info" }, h("h2", {}, "Wechselrichter und Optimierer"), $.vCmpInfo),
          $.vCmpNote, $.vCompare)),
        ($.vRankSec = h("section", { class: "by-day", hidden: true }, $.vRankHead, $.vRank)),
        ($.vCmpEmpty = h("section", { hidden: true }, h("p", { class: "empty" },
          "Für den Vergleich braucht es die Tigo-Optimierer (Integration tigo_rs485) und für die Spalten des Wechselrichters seine Sensoren.")))),
      money: h("main", { hidden: true }, $.mBody = h("div", {}, h("p", { class: "empty" }, "Wird geladen."))),
      analysis: h("main", { hidden: true },
        ($.vFindSec = h("section", {}, h("h2", {}, "Die letzten 7 Tage"), $.vFind)),
        h("section", {}, h("h2", {}, "Export"),
          h("p", { class: "reason" }, "Eine CSV-Datei mit Wechselrichter und Optimierern im Zeitraster, Tageswerten je Paneel und der Anlage. Zum Auswerten in einer Tabelle oder mit einer KI."),
          h("p", {}, $.vExportBtn))),
    };
  }

  _num(id, kind) {
    if (!id) return null;
    const st = this._hass?.states?.[id];
    if (!st || isGap(st.state)) return null;
    let value = Number(st.state);
    if (!Number.isFinite(value)) return null;
    const unit = String(st.attributes?.unit_of_measurement || "").toLowerCase();
    if (kind === "power") value *= { kw: 1000, mw: 1e6 }[unit] || 1;
    if (kind === "energy") value *= { wh: 0.001, mwh: 1000 }[unit] || 1;
    return value;
  }

  _pvHasInverter() {
    const cfg = this._cfg?.entities || {};
    return PV_INVERTER_KEYS.some((key) => cfg[key]);
  }

  _pvConfigured() {
    return this._pvHasInverter() || Boolean(this._cfg?.entities?.ent_pv_power) || Boolean(this._pvLayout?.panels?.length);
  }

  _pvStrings() {
    return pvStrings(this._pvLayout, this._cfg?.settings, this._cfg?.entities, this._cfg?.flaeche);
  }

  async _pvEnsureLayout(force = false) {
    if (this._pvLayout && !force) return this._pvLayout;
    try {
      this._pvLayout = await this._hass.callWS({ type: `${DOMAIN}/layout` });
    } catch (_err) {
      this._pvLayout = { found: false, panels: [], strings: [], installation: {} };
    }
    this._pvGrid = this._pvLayout.grid || {};
    const known = new Set(this._pvLayout.panels.map((p) => p.label));
    for (const label of [...this._pvSel.keys()]) if (!known.has(label)) this._pvSel.delete(label);
    this._buildTiles();
    this._buildChips();
    return this._pvLayout;
  }

  _pvLive() {
    const cfg = this._snap.entities;
    const mppt = [1, 2].map((k) => {
      const v = this._num(cfg[`ent_mppt${k}_voltage`]);
      const i = this._num(cfg[`ent_mppt${k}_current`]);
      let p = this._num(cfg[`ent_mppt${k}_power`], "power");
      if (p === null && isNum(v) && isNum(i)) p = v * i;
      const configured = Boolean(cfg[`ent_mppt${k}_power`] || cfg[`ent_mppt${k}_voltage`] || cfg[`ent_mppt${k}_current`]);
      return { k, configured, p, v, i };
    });
    const panels = (this._pvLayout?.panels || []).map((p) => ({
      label: p.label, string: p.string,
      power: this._num(p.entities.power, "power"),
      vin: this._num(p.entities.voltage_in),
      vout: this._num(p.entities.voltage_out),
      current: this._num(p.entities.current),
      temp: this._num(p.entities.temperature),
      today: this._num(p.entities.energy_today, "energy"),
    }));
    const sum = (list) => (list.some(isNum) ? list.reduce((a, b) => a + (isNum(b) ? b : 0), 0) : null);
    let total = this._num(cfg.ent_pv_power, "power");
    if (total === null) total = sum(mppt.filter((m) => m.configured).map((m) => m.p));
    const tigo = sum(panels.map((p) => p.power));
    if (total === null) total = tigo;
    const strings = this._pvStrings().map((s) => {
      const members = panels.filter((p) => s.panels.includes(p.label));
      return {
        ...s, members,
        median: median(members.map((p) => p.power)),
        mediane: pvMediane(s.flaechen, (label) => members.find((p) => p.label === label)?.power ?? null),
        power: sum(members.map((p) => p.power)),
        vout: sum(members.map((p) => p.vout)),
        today: sum(members.map((p) => p.today)),
      };
    });
    const instToday = this._num(this._pvLayout?.installation?.energy_today, "energy");
    return {
      total, tigo, mppt, panels, strings,
      tigoToday: instToday ?? sum(panels.map((p) => p.today)),
      status: inverterStatus(this._state("ent_inv_status")?.state),
      freq: this._num(cfg.ent_grid_frequency),
      pvToday: this._num(cfg.ent_pv_energy_today, "energy"),
      loadToday: this._num(cfg.ent_load_energy_today, "energy"),
      impToday: this._num(this._cfg.bilanz?.netzbezug_heute || cfg.ent_import_energy_today, "energy"),
      expToday: this._num(this._cfg.bilanz?.einspeisung_heute || cfg.ent_export_energy_today, "energy"),
    };
  }

  /** Kacheln „Paneele jetzt“, einmal je Layout gebaut und danach nur aktualisiert. */
  _buildTiles() {
    this._tiles = new Map();
    for (const s of this._pvStrings()) {
      for (const label of s.panels) {
        const fill = h("i", { class: "fill" });
        const value = h("b", {}, "–");
        const btn = h("button", {
          class: "tile", "aria-pressed": "false",
          onclick: () => { if (!this._pvArrange) this._togglePanel(label, true); },
          onpointerdown: (e) => this._pvDragStart(e, label),
          onkeydown: (e) => this._pvKey(e, label),
        }, fill, h("span", {}, label), value);
        this._tiles.set(label, { btn, fill, value });
      }
    }
    this._layoutTiles();
  }

  /** Ohne Anordnung nach String gruppiert, sonst im Raster wie auf dem Dach. Beim Anordnen mit freiem Rand. */
  _layoutTiles() {
    const $ = this.$;
    if (!this._tiles) return;
    const groups = this._pvStrings();
    const arrange = this._pvArrange;
    const saved = Object.keys(this._pvGrid).length > 0;
    $.vArrangeBtn.hidden = !this._hass?.user?.is_admin;
    $.vArrangeBtn.textContent = arrange ? "Fertig" : "Anordnen";
    $.vArrangeBtn.setAttribute("aria-pressed", String(arrange));
    $.vResetBtn.hidden = !(arrange && saved);
    $.vArrangeNote.hidden = !arrange;
    $.vTileMetric.hidden = arrange;
    if (arrange) this._pvScrubEnd();
    $.vDay.hidden = arrange || !this._pvDay;
    $.vDay.style.maxWidth = "";
    const focused = this.shadowRoot.activeElement;
    const name = (s) => (s.name ? `String ${s.name}` : "Ohne String");
    for (const { btn } of this._tiles.values()) {
      btn.style.gridArea = "";
      btn.classList.toggle("striped", (arrange || saved) && groups.length > 1);
    }
    if (!arrange && !saved) {
      $.vTiles.replaceChildren(...groups.map((s) => h("div", { class: "tile-group" },
        groups.length > 1 || s.name ? h("h3", {}, name(s)) : null,
        h("div", { class: "tile-row" }, s.panels.map((label) => this._tiles.get(label).btn)))));
    } else {
      const pos = (this._pvPos = pvGridPlace(groups.map((s) => s.panels), this._pvGrid));
      const m = arrange ? 1 : 0;
      const cells = Object.values(pos);
      const rows = Math.max(0, ...cells.map((p) => p[0] + 1)) + 2 * m;
      const cols = Math.max(0, ...cells.map((p) => p[1] + 1)) + 2 * m;
      const used = new Set(cells.map((p) => `${p[0] + m},${p[1] + m}`));
      const grid = h("div", { class: arrange ? "tile-grid arranging" : "tile-grid", style: `--rows: ${rows}; --cols: ${cols}` });
      // leere Zellen halten Lücken auf dem Dach offen und zeigen beim Anordnen, wohin eine Kachel kann
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          if (!used.has(`${r},${c}`)) grid.append(h("i", { class: "cell", style: `grid-area: ${r + 1} / ${c + 1}` }));
        }
      }
      groups.forEach((s, i) => {
        for (const label of s.panels) {
          const { btn } = this._tiles.get(label);
          btn.style.gridArea = `${pos[label][0] + m + 1} / ${pos[label][1] + m + 1}`;
          btn.style.setProperty("--si", i);
          grid.append(btn);
        }
      });
      const key = groups.length > 1
        ? h("p", { class: "tile-key" }, groups.map((s, i) => h("span", {}, h("i", { style: `--si: ${i}` }), name(s))))
        : null;
      $.vTiles.replaceChildren(...[grid, key].filter(Boolean));
      // die Zeitleiste so breit wie das Raster (Spalten höchstens 76 px, Abstand 6 px)
      if (!arrange) $.vDay.style.maxWidth = `${cols * 76 + (cols - 1) * 6}px`;
    }
    if (focused && this.shadowRoot.activeElement !== focused && $.vTiles.contains(focused)) focused.focus();
  }

  _pvSetArrange(on) {
    this._pvArrange = on;
    this._layoutTiles();
  }

  _pvResetGrid() {
    this._pvGrid = {};
    this._call("set_grid", { grid: {} });
    this._pvSetArrange(false);
  }

  /** Setzt ein Paneel auf eine Zelle (ab 0, -1 ist der freie Rand) und speichert die Anordnung. */
  _pvMoveTo(label, row, col) {
    const [r, c] = this._pvPos[label];
    if ((r === row && c === col) || row > 99 || col > 99) return;
    this._pvGrid = pvGridMove(this._pvPos, label, row, col);
    this._layoutTiles();
    this._call("set_grid", { grid: this._pvGrid });
  }

  _pvKey(e, label) {
    const step = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[e.key];
    if (!this._pvArrange || !step) return;
    e.preventDefault();
    const [r, c] = this._pvPos[label];
    this._pvMoveTo(label, r + step[0], c + step[1]);
  }

  /** Ziehen mit Maus, Finger oder Stift; die Kachel rastet beim Loslassen in der Zelle unter dem Zeiger ein. */
  _pvDragStart(e, label) {
    if (!this._pvArrange || e.button > 0) return;
    const { btn } = this._tiles.get(label);
    const grid = btn.parentElement;
    const css = getComputedStyle(grid);
    const rows = css.gridTemplateRows.split(" ").map(parseFloat);
    const cols = css.gridTemplateColumns.split(" ").map(parseFloat);
    const gapY = parseFloat(css.rowGap) || 0;
    const gapX = parseFloat(css.columnGap) || 0;
    const box = grid.getBoundingClientRect();
    const x0 = e.clientX;
    const y0 = e.clientY;
    let cell = this._pvPos[label];
    const drop = h("i", { class: "drop" });
    const show = () => { drop.style.gridArea = `${cell[0] + 2} / ${cell[1] + 2}`; };
    show();
    grid.append(drop);
    btn.classList.add("dragging");
    btn.setPointerCapture?.(e.pointerId);
    const move = (ev) => {
      btn.style.transform = `translate(${ev.clientX - x0}px, ${ev.clientY - y0}px)`;
      cell = [gridTrackAt(rows, gapY, ev.clientY - box.top) - 1, gridTrackAt(cols, gapX, ev.clientX - box.left) - 1];
      show();
    };
    const end = (ev) => {
      for (const [type, fn] of listeners) btn.removeEventListener(type, fn);
      btn.classList.remove("dragging");
      btn.style.transform = "";
      drop.remove();
      if (ev.type === "pointerup") this._pvMoveTo(label, cell[0], cell[1]);
    };
    const listeners = [["pointermove", move], ["pointerup", end], ["pointercancel", end]];
    for (const [type, fn] of listeners) btn.addEventListener(type, fn);
  }

  _buildChips() {
    const $ = this.$;
    this._chips = new Map();
    const groups = this._pvStrings();
    const nodes = [];
    for (const s of groups) {
      if (groups.length > 1) nodes.push(h("span", { class: "chip-head" }, s.name ? `String ${s.name}` : "Ohne String"));
      for (const label of s.panels) {
        const sw = h("i", {});
        const btn = h("button", { class: "chip", "aria-pressed": "false", onclick: () => this._togglePanel(label) }, sw, label);
        this._chips.set(label, { btn, sw });
        nodes.push(btn);
      }
    }
    nodes.push(h("button", { class: "plain", onclick: () => { this._pvSel.clear(); this._pvSelChanged(); } }, "Keins hervorheben"));
    $.vChips.replaceChildren(...nodes);
    this._pvSelChanged(false);
  }

  _togglePanel(label, fromTile = false) {
    if (this._pvSel.has(label)) {
      this._pvSel.delete(label);
    } else {
      const used = new Set(this._pvSel.values());
      const slot = Array.from({ length: PANEL_SLOTS }, (_x, i) => i + 1).find((i) => !used.has(i));
      if (!slot) {
        this.$.vPickNote.textContent = `Höchstens ${PANEL_SLOTS} Paneele gleichzeitig. Wähle zuerst eines ab.`;
        return;
      }
      this._pvSel.set(label, slot);
    }
    if (fromTile && this._pvView !== "panels") {
      this._pvView = "panels";
      for (const b of this.$.vViews.children) b.setAttribute("aria-pressed", String(b.textContent === "Paneele"));
      this._pvShowPick();
    }
    this._pvSelChanged();
  }

  _pvSelChanged(draw = true) {
    for (const [label, ref] of this._chips || []) {
      const slot = this._pvSel.get(label);
      ref.btn.setAttribute("aria-pressed", String(Boolean(slot)));
      ref.sw.style.background = slot ? `var(--p${slot})` : "";
    }
    for (const [label, ref] of this._tiles || []) {
      const slot = this._pvSel.get(label);
      ref.btn.setAttribute("aria-pressed", String(Boolean(slot)));
      ref.btn.style.setProperty("--sel", slot ? `var(--p${slot})` : "transparent");
    }
    this.$.vPickNote.textContent = this._pvSel.size ? "" : "Wähle Paneele, um sie hervorzuheben. Grau: alle übrigen.";
    if (draw) this._pvLoadMetric().then(() => this._drawPv());
  }

  _pvShowPick() {
    this.$.vPick.hidden = this._pvView !== "panels" || !this._pvLayout?.panels?.length;
  }

  _renderPv() {
    const $ = this.$;
    if (!this._snap || !$.vHeadline) return;
    const configured = this._pvConfigured();
    const hasTigo = Boolean(this._pvLayout?.panels?.length);
    $.vNote.hidden = configured || !this._pvLayout;
    for (const el of [$.vFactsSec, $.vSheet, $.vFindSec]) el.hidden = !configured;
    $.vTilesWrap.hidden = !hasTigo;
    $.vRankSec.hidden = !hasTigo;
    $.vCmpSec.hidden = !(hasTigo && this._pvHasInverter());
    $.vCmpEmpty.hidden = hasTigo;
    $.vExportBtn.disabled = !configured;
    $.vViews.hidden = !hasTigo;
    this._pvShowPick();
    if (!configured) {
      this._zeigeHaus(false);
      $.vHeadline.textContent = this._pvLayout ? "Noch keine PV-Daten." : "Die PV-Daten werden geladen.";
      $.vSub.textContent = "";
      $.vFault.hidden = true;
      return;
    }
    const v = this._pvLive();
    $.vHeadline.textContent = isNum(v.total) && v.total > 30 ? `Das Dach liefert gerade ${fmtKw(v.total)}.` : "Das Dach liefert gerade nichts.";
    const bits = [];
    // Kopf: jetzt und heute. this._pvToday gehört zum gezeigten Tag, für heute taugt er nur, solange der heute ist.
    const pvDay = this._pvToday;
    const past = Boolean(this._pv48) && this._pv48.day !== null;
    const today = v.pvToday ?? (past ? null : pvDay?.inv) ?? v.tigoToday;
    const mitHaus = this._renderHaus(v, today);
    if (isNum(today) && !mitHaus) bits.push(`Heute ${fmtKwh(today)} erzeugt.`);
    if (hasTigo) {
      const awake = v.panels.filter((p) => p.power > 0).length;
      const anyLight = v.strings.some((s) => s.median >= PV_LIMITS.dropoutOthersW);
      if (!awake) bits.push("Die Optimierer melden sich, sobald wieder Licht auf die Module fällt.");
      else if (awake === v.panels.length) bits.push(`Alle ${v.panels.length} Optimierer melden sich.`);
      else if (anyLight) bits.push(`${awake} von ${v.panels.length} Optimierern melden sich.`);
      const notes = [];
      for (const s of v.strings) {
        for (const p of s.members) {
          const med = s.mediane.get(p.label);
          if (!(med >= 50)) continue;
          const zweite = s.flaechen.find((g) => g.name && g.panels.includes(p.label));
          if (!isNum(p.power) || p.power <= PV_LIMITS.dropoutW) notes.push([0, `${p.label} liefert gerade nichts.`]);
          else if (p.power < 0.8 * med) notes.push([p.power / med, `${p.label} liefert gerade ${fmtPct(1 - p.power / med)} weniger als der Median ${zweite ? `der Fläche ${zweite.name}` : "im String"}.`]);
        }
      }
      notes.sort((a, b) => a[0] - b[0]);
      bits.push(...notes.slice(0, 2).map((n) => n[1]));
    }
    // „Wartet“ ist nachts normal; erwähnt wird ein anderer Zustand nur, solange Licht da ist
    if (v.status && !v.status.ok && !v.status.fault && (v.total > 30 || ![0, 1].includes(v.status.code))) {
      bits.push(`Wechselrichter: ${v.status.text}.`);
    }
    this._schreibeLage(bits.join(" "), v);

    // Kacheln; solange auf der Zeitleiste eine Uhrzeit gewählt ist, bleiben sie bei deren Werten
    this._pvTodayKwh = today;
    if (this._pvScrubAt === null) {
      this._pvPaintTiles(v.strings);
      this._pvDayIdle();
    }

    // Kennwerte: Erzeugung bis Hausverbrauch für den gezeigten Tag, MPPT, Wechselrichter und Optimierer jetzt
    const w = dayWord(this._pv48?.day ?? Date.now(), Date.now());
    const items = [];
    const made = past ? pvDay?.inv ?? pvDay?.tigo : today;
    const madeTigo = past ? pvDay?.tigo : v.tigoToday;
    if (isNum(made)) {
      const hint = this._pvHasInverter() && hasTigo && isNum(madeTigo) ? `Optimierer: ${fmtKwh(madeTigo)}` : "";
      items.push([`Erzeugung ${w}`, fmtKwh(made), hint]);
    }
    const peak = pvDay?.peak;
    if (peak) items.push([`Spitze ${w}`, fmtKw(peak.w), `um ${tfTime.format(new Date(peak.t))} Uhr`]);
    // die Tageszähler zeigen nur heute; für frühere Tage gilt ihr Zuwachs aus der Langzeitstatistik
    const c = past ? (this._pvPast?.day === this._pv48.day ? this._pvPast : {})
      : { pv: v.pvToday, imp: v.impToday, exp: v.expToday, load: v.loadToday };
    const bil = tagesBilanz(c);
    const src = (menge) => ` (${quelleVon(this._cfg.herkunft, menge) || "Wechselrichter"})`;
    if (bil.selfUse !== null) items.push(["Eigenverbrauch", fmtPct(bil.selfUse), `${fmtKwh(c.exp)} eingespeist${src("einspeisung")}`]);
    if (isNum(bil.use)) {
      const net = isNum(c.imp) ? `${fmtKwh(c.imp)} aus dem Netz${src("netzbezug")}` : "";
      items.push([bil.whole ? `Verbrauch ${w}` : `Hausverbrauch ${w}`, fmtKwh(bil.use), net]);
    }
    for (const m of v.mppt.filter((x) => x.configured)) {
      const value = [isNum(m.v) && `${nf0.format(m.v)} V`, isNum(m.i) && `${nf1.format(m.i)} A`].filter(Boolean).join(" · ") || fmtW(m.p);
      items.push([`MPPT ${m.k}`, value, isNum(m.p) && value !== fmtW(m.p) ? fmtW(m.p) : ""]);
    }
    if (v.status) items.push(["Wechselrichter", v.status.text, isNum(v.freq) ? `Netz ${nf1.format(v.freq)} Hz` : ""]);
    else if (isNum(v.freq)) items.push(["Netzfrequenz", `${nf1.format(v.freq)} Hz`]);
    if (hasTigo) {
      const temps = v.panels.map((p) => p.temp).filter(isNum);
      items.push(["Optimierer", `${v.panels.filter((p) => p.power > 0).length} von ${v.panels.length}`,
        temps.length ? `melden sich, bis ${fmtC(Math.max(...temps))}` : "melden sich"]);
    }
    this._renderHerkunft(settingsPath());
    $.vFacts.replaceChildren(...items.map(([label, value, hint]) =>
      h("div", {}, h("dt", {}, label), h("dd", {}, value, hint ? h("small", {}, hint) : null))));

    if (hasTigo && this._pvHasInverter()) this._renderPvCompare(v);
    if (hasTigo) this._renderPvRank(v);
  }

  /* ------------------------------------------------------- Hausbild */

  _mehrInfo(id) {
    if (id) this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: id }, bubbles: true, composed: true }));
  }

  _buildHaus(settingsHref, nav) {
    const $ = this.$;
    const ids = () => this._cfg?.hausbild?.entitaeten || {};
    const oeffnet = {
      akku: () => ids().soc || ids().akku,
      netz: () => ids().netz,
      auto: () => ids().wallbox,
    };
    $.hTeile = {};
    for (const [key, name, icon] of HAUS_TEILE) {
      const kopf = h("span", { class: "name" });
      kopf.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icon}</svg>${name}`;
      const wert = h("b", {});
      const text = h("span", {});
      // der Verbrauch des Hauses ist gerechnet und hat keinen eigenen Sensor
      const el = h(oeffnet[key] ? "button" : "div", {
        class: "haus-schild", hidden: true, ...(oeffnet[key] && { onclick: () => this._mehrInfo(oeffnet[key]()) }),
      }, kopf, wert, text);
      $.hTeile[key] = { el, wert, text };
    }
    $.hFuell = h("i", {});
    $.hStand = h("span", { class: "akku-stand", "aria-hidden": "true", hidden: true }, $.hFuell);
    $.hTeile.akku.el.append($.hStand);
    $.hZahl = h("b", {});
    $.hHeute = h("em", {});
    $.hHeuteZeile = h("span", {}, "heute ", $.hHeute);
    $.hBilder = {
      tag: h("img", { alt: "", width: 1200, height: 1200, decoding: "sync" }),
      nacht: h("img", { alt: "", width: 1200, height: 1200, decoding: "sync" }),
    };
    $.hBild = h("div", { class: "haus-bild" }, $.hBilder.tag, $.hBilder.nacht);
    $.hLinien = s("svg", { class: "haus-linien", "aria-hidden": "true" });
    $.hReihe = h("div", { class: "haus-reihe" }, ["haus", "netz", "auto"].map((key) => $.hTeile[key].el));
    $.hWahl = h("a", { class: "haus-wahl", hidden: true, href: settingsHref, onclick: nav }, "Sensoren für Netz, Akku und Auto wählen");
    return ($.vHaus = h("div", { class: "haus", hidden: true },
      h("button", { class: "haus-zahl", onclick: () => this._mehrInfo(this._cfg?.entities?.ent_pv_power) },
        $.hZahl, h("span", {}, "vom Dach"), $.hHeuteZeile),
      $.hTeile.akku.el, $.hBild, $.hLinien, $.hReihe, $.hWahl));
  }

  _zeigeHaus(an) {
    this.$.vHaus.hidden = !an;
    this.$.vLage.classList.toggle("mit-haus", an);
  }

  /** Füllt das Hausbild; false, wenn es in den Optionen abgeschaltet ist. */
  _renderHaus(v, heute) {
    const $ = this.$;
    const cfg = this._cfg?.hausbild;
    this._zeigeHaus(Boolean(cfg?.an));
    if (!cfg?.an) return false;
    const { entitaeten: ids, vorzeichen } = cfg;
    const sonne = this._hass?.states?.["sun.sun"]?.state;
    const zeit = hausZeit(v.total, sonne);
    // nachts schläft der Wechselrichter und meldet nichts, das Dach liefert dann 0
    const pv = v.total ?? (zeit === "nacht" ? 0 : null);
    const watt = (key) => {
      if (!ids[key]) return undefined;
      const w = this._num(ids[key], "power");
      return w === null ? null : w * (vorzeichen[key] ?? 1);
    };
    const soc = ids.soc ? this._num(ids.soc) : undefined;
    const werte = hausWerte({ pv, netz: watt("netz"), akku: watt("akku"), soc, wallbox: watt("wallbox") });
    for (const [key, teil] of Object.entries($.hTeile)) {
      const w = werte[key];
      teil.el.hidden = !w;
      if (!w) continue;
      setzeText(teil.wert, w.wert);
      setzeText(teil.text, w.text);
    }
    $.hStand.hidden = !isNum(soc);
    if (isNum(soc)) $.hFuell.style.width = `${Math.min(100, Math.max(0, soc))}%`;
    const [zahl, einheit] = hausZahl(pv);
    if ($.hZahl.textContent !== zahl + einheit) $.hZahl.replaceChildren(zahl, h("small", {}, einheit));
    $.hHeuteZeile.hidden = !isNum(heute);
    setzeText($.hHeute, fmtKwh(heute));
    $.hReihe.hidden = !["haus", "netz", "auto"].some((key) => werte[key]);
    $.hWahl.hidden = Object.keys(werte).length > 0;
    $.vHaus.classList.toggle("nacht", zeit === "nacht");
    const bild = $.hBilder[zeit];
    if (!bild.getAttribute("src")) bild.src = `/solar_static/haus-${zeit}.webp?v=${this._cfg.version}`;
    for (const img of Object.values($.hBilder)) img.classList.toggle("da", img === bild);
    const stand = JSON.stringify(Object.entries(werte).map(([key, w]) => [key, w.aktiv]));
    if (stand !== this._hausStand) {
      this._hausStand = stand;
      this._hausAktiv = Object.fromEntries(JSON.parse(stand));
      this._drawHausLinien();
    }
    return true;
  }

  /** Linien von den Schildern zu ihrem Ort im Bild, gedämpft, wenn dort gerade nichts fließt. */
  _drawHausLinien() {
    const $ = this.$;
    const feld = $.vHaus.getBoundingClientRect();
    if (!feld.width || !this._hausAktiv) return;
    const bild = $.hBild.getBoundingClientRect();
    const teile = [];
    for (const [key, aktiv] of Object.entries(this._hausAktiv)) {
      const schild = $.hTeile[key].el.getBoundingClientRect();
      const [ax, ay] = HAUS_ZIELE[key];
      const zx = bild.left - feld.left + ax * bild.width;
      const zy = bild.top - feld.top + ay * bild.height;
      const oben = key === "akku"; // hängt über dem Bild, die Linie geht nach unten
      const sx = schild.left - feld.left + schild.width * (oben ? 0.7 : 0.5);
      const sy = (oben ? schild.bottom : schild.top) - feld.top;
      teile.push(s("g", { class: aktiv ? "" : "ruht" },
        s("path", { d: `M${sx.toFixed(1)} ${sy.toFixed(1)}V${(sy + (zy - sy) * 0.35).toFixed(1)}L${zx.toFixed(1)} ${zy.toFixed(1)}` }),
        s("circle", { class: "hof", cx: zx.toFixed(1), cy: zy.toFixed(1), r: 7 }),
        s("circle", { cx: zx.toFixed(1), cy: zy.toFixed(1), r: 3.5 })));
    }
    $.hLinien.replaceChildren(...teile);
  }

  /**
   * Satz zur Lage unter dem Hausbild. Seine Länge wechselt mit den Werten und schob die Kacheln darunter hin und her
   * (Safari gleicht das nicht aus). Deshalb bleibt er stehen, solange er oben aus dem Bild gescrollt ist, und
   * sein Platz wächst nur und schrumpft erst bei neuer Breite.
   */
  _schreibeLage(text, v) {
    const { $ } = this;
    const feld = $.vLageText.getBoundingClientRect();
    if (feld.height && feld.bottom < 0) return;
    setzeText($.vSub, text);
    $.vFault.hidden = !v.status?.fault;
    if (v.status?.fault) {
      $.vFault.textContent = `Der Wechselrichter meldet einen Fehler: ${v.status.text}${v.status.code !== null ? ` (Code ${v.status.code})` : ""}.`;
    }
    const breite = Math.round(feld.width);
    if (breite !== this._lageBreite) {
      this._lageBreite = breite;
      this._lageHoehe = 0;
      $.vLageText.style.minHeight = "";
    }
    const hoehe = breite ? Math.ceil($.vLageText.getBoundingClientRect().height) : 0;
    if (hoehe > (this._lageHoehe || 0)) {
      this._lageHoehe = hoehe;
      $.vLageText.style.minHeight = `${hoehe}px`;
    }
  }

  /** Welche Menge von welchem Gerät kommt, und ob ein gewählter Zähler gerade nicht gilt. */
  _renderHerkunft(href) {
    const { $ } = this;
    const rows = herkunftZeilen(this._cfg?.herkunft);
    $.vSrcSec.hidden = !rows.length;
    if (!rows.length) return;
    const nav = (ev) => {
      ev.preventDefault();
      history.pushState(null, "", href);
      window.dispatchEvent(new CustomEvent("location-changed"));
    };
    $.vSrc.replaceChildren(
      h("dl", { class: "src" }, rows.flatMap((z) => [
        h("dt", {}, z.menge),
        h("dd", {}, h("b", {}, z.quelle), h("small", {}, z.entity), z.warn ? h("small", { class: "warn" }, z.warn) : null)])),
      ...(rows.some((z) => z.warn) ? [h("p", { class: "note error" },
        "Ein gewählter Zähler ist nicht nutzbar. Bitte neu wählen. ", h("a", { href, onclick: nav }, "Öffnen"))] : []),
      h("p", { class: "foot" }, "Gilt für heute, frühere Tage, die Bilanzsensoren und den Ertrag. Leistung, Spannung und Strom kommen immer vom Wechselrichter oder von den Optimierern. Bezug und Einspeisung zählt der Wechselrichter auch selbst; damit rechnet Solar nur, wo der Netzzähler nicht nutzbar ist oder für einen früheren Zeitraum keine Werte hat. Verbrauch = Erzeugung − Einspeisung + Bezug, also Haus und Laden des Akkus."));
  }

  /**
   * Kacheln aus Werten je String: [{ members: [{ label, power, vin?, current?, temp?, today? }], mediane }].
   * mediane: Label -> Median der Vergleichsgruppe, leer ohne Bewertung.
   * at: Uhrzeit als Text, wenn die Werte von der Zeitleiste stammen; null für jetzt.
   */
  _pvPaintTiles(strings, at = null) {
    const metric = this._pvTileMetric;
    const max = Math.max(metric === "power" ? 1 : 0.1,
      ...strings.flatMap((s) => s.members.map((p) => pvTileReading(p, metric).value ?? 0)));
    for (const s of strings) {
      for (const p of s.members) {
        const ref = this._tiles?.get(p.label);
        if (!ref) continue;
        const r = pvTileReading(p, metric);
        // Einheit extra, damit sie auf sehr schmalen Kacheln wegfallen kann
        ref.value.replaceChildren(...(r.value !== null ? [r.text, h("small", { class: "u" }, ` ${r.unit}`)] : ["–"]));
        ref.fill.style.height = `${(Math.max(0, r.value ?? 0) / max) * 100}%`;
        const med = s.mediane?.get(p.label);
        const lit = med >= 50;
        ref.btn.classList.toggle("off", lit && !(p.power > PV_LIMITS.dropoutW));
        ref.btn.classList.toggle("low", lit && p.power > PV_LIMITS.dropoutW && p.power < 0.8 * med);
        const electric = [isNum(p.vin) && `${nf1.format(p.vin)} V`, isNum(p.current) && `${nf1.format(p.current)} A`];
        const details = at ? `um ${at}` : [...electric, isNum(p.temp) && fmtC(p.temp), isNum(p.today) && `heute ${fmtKwh(p.today)}`]
          .filter(Boolean).join(", ");
        const atValues = [fmtW(p.power), ...electric].filter(Boolean).join(", ");
        ref.btn.title = at ? `${p.label} ${details}: ${atValues}` : `${p.label}${details ? `: ${details}` : ""}`;
        ref.btn.setAttribute("aria-label", `Paneel ${p.label}, ${fmtW(p.power)}${details ? `, ${details}` : ""}`);
      }
    }
  }

  /** Kacheln auf Leistung, Spannung oder Strom; die Werte für die Zeitleiste werden bei Bedarf nachgeladen. */
  async _pvSetTileMetric(metric) {
    this._pvTileMetric = metric;
    if (this._pvScrubAt === null) this._renderPv();
    const set = this._pv48;
    if (metric === "power" || !set || set.panels[metric]) return;
    try {
      await this._pvLoadPanelMetric(set, metric);
    } catch (_err) {
      // ohne Verlauf zeigt die Zeitleiste „–“ auf den Kacheln, die aktuellen Werte bleiben
    }
  }

  /** Zeitleiste unter den Kacheln: Leistung der Anlage über den hellen Teil des Tages. */
  _drawPvDay() {
    const $ = this.$;
    if (!$?.vDay || this._tab !== "now") return;
    const set = this._pv48;
    const total = set ? set.inv.total || this._pvTigoSum(set, null) : null;
    // ein früherer Tag zeigt nur sich selbst; das Ausweichen auf den Tag davor gilt nur heute vor dem ersten Licht
    const past = Boolean(set) && set.day !== null;
    let win = total ? pvDayWindow(total, set.t0, set.step, past ? set.t1 - 1 : Date.now()) : null;
    if (win && past && win.day !== "today") win = null;
    this._pvDay = win ? { ...win, set, total } : null;
    $.vDay.hidden = !win || this._pvArrange;
    if (!win) {
      this._pvScrubEnd();
      return;
    }
    const W = Math.floor($.vDayPlot.clientWidth);
    if (W < 120) return;
    const H = 52; // Unterkante der Fläche
    const top = 6;
    const height = H + 18;
    const span = win.to - win.from;
    const xt = (t) => ((t - win.from) / span) * W;
    const x = (i) => xt(set.t0 + (i + 0.5) * set.step);
    const hi = Math.max(1, ...total.slice(win.i0, win.last + 1).filter(isNum)) * 1.06;
    const y = (v) => top + (H - top) * (1 - Math.max(0, v) / hi);
    const svg = s("svg", { width: W, height, viewBox: `0 0 ${W} ${height}`, "aria-hidden": "true" });
    // volle Stunden, beschriftet so dicht, wie die Breite erlaubt
    const every = [1, 2, 3, 4, 6].find((k) => (W / (span / 3600e3)) * k >= 44) ?? 6;
    for (let t = win.from; t <= win.to; t += 3600e3) {
      const d = new Date(t);
      if (d.getHours() % every) continue;
      svg.append(s("line", { x1: xt(t), x2: xt(t), y1: top, y2: H, class: "grid" }),
        s("text", { x: Math.min(W - 15, Math.max(15, xt(t))), y: height - 4, class: "tick", "text-anchor": "middle" }, tfTime.format(d)));
    }
    let line = "";
    let area = "";
    let run = null; // erstes Raster des laufenden Stücks; Lücken trennen die Fläche
    const close = (i) => { area += `L${x(i).toFixed(1)} ${H}L${x(run).toFixed(1)} ${H}Z`; };
    for (let i = win.i0; i <= win.last; i++) {
      if (!isNum(total[i])) {
        if (run !== null) close(i - 1);
        run = null;
        continue;
      }
      const p = `${run === null ? "M" : "L"}${x(i).toFixed(1)} ${y(total[i]).toFixed(1)}`;
      line += p;
      area += p;
      if (run === null) run = i;
    }
    if (run !== null) close(win.last);
    const dot = s("circle", { r: 4 });
    const cursor = s("g", { class: "cursor", visibility: "hidden" }, s("line", { x1: 0, x2: 0, y1: 0, y2: H }), dot);
    svg.append(s("path", { d: area, class: "area" }), s("path", { d: line, class: "line" }),
      s("line", { x1: 0, x2: W, y1: H, y2: H, class: "axis" }));
    // heute, solange der Tag läuft: Punkt am letzten Wert
    if (!past && win.day === "today" && Date.now() < win.to) {
      svg.append(s("circle", { cx: x(win.last).toFixed(1), cy: y(total[win.last]).toFixed(1), r: 3, class: "now" }));
    }
    svg.append(cursor);
    $.vDayPlot.replaceChildren(svg);
    this._pvDayDraw = { x, y, cursor, dot };
    $.vDay.setAttribute("aria-valuemin", "0");
    $.vDay.setAttribute("aria-valuemax", String(win.last - win.i0));
    if (this._pvScrubAt !== null) this._pvScrubTo(Math.round((this._pvScrubAt - set.t0) / set.step));
    else this._pvDayIdle();
  }

  /** Beschriftung der Zeitleiste, solange die Kacheln jetzt zeigen. */
  _pvDayIdle() {
    const $ = this.$;
    const day = this._pvDay;
    if (!day || this._pvScrubAt !== null) return;
    const w = this._pvDayWord(day);
    const kwh = w === "heute" && isNum(this._pvTodayKwh) ? this._pvTodayKwh : pvEnergy(day.total, day.i0, day.last, day.set.step);
    $.vDayWhen.textContent = nameOf(w);
    $.vDayValue.textContent = fmtKwh(kwh);
    $.vDayHint.hidden = false;
    this._pvDayDraw?.cursor.setAttribute("visibility", "hidden");
    $.vDay.setAttribute("aria-valuenow", String(day.last - day.i0));
    $.vDay.setAttribute("aria-valuetext", `Paneele jetzt; ${w} ${fmtKwh(kwh)}`);
  }

  /** „heute“, „gestern“ oder „am 17. November“ für den Tag auf der Zeitleiste. */
  _pvDayWord(day) {
    const now = Date.now();
    return day.set.day !== null ? dayWord(day.set.day, now) : day.day === "today" ? "heute" : "gestern";
  }

  /** Zeigt auf den Kacheln die Werte zum Raster i der Zeitleiste. */
  _pvScrubTo(i) {
    const $ = this.$;
    const day = this._pvDay;
    if (!day) return;
    const { set, total } = day;
    const b = Math.min(day.last, Math.max(day.i0, i));
    this._pvScrubAt = set.t0 + b * set.step;
    const clock = `${tfTime.format(new Date(this._pvScrubAt))} Uhr`;
    const w = this._pvDayWord(day);
    const at = w === "heute" ? "" : `${w} `;
    const val = (metric, label) => set.panels[metric]?.get(label)?.[b] ?? null;
    this._pvPaintTiles(this._pvStrings().map((s) => {
      const members = s.panels.map((label) => ({
        label, power: val("power", label), vin: val("voltage_in", label), current: val("current", label),
      }));
      return { members, mediane: pvMediane(s.flaechen, (label) => val("power", label)) };
    }), clock);
    $.vTiles.classList.add("past");
    $.vTilesHead.textContent = `Paneele ${at}um ${clock}`;
    $.vDayWhen.textContent = `${nameOf(w)}, ${clock}`;
    $.vDayValue.textContent = fmtKw(total[b]);
    $.vDayHint.hidden = true;
    const draw = this._pvDayDraw;
    if (draw) {
      draw.cursor.setAttribute("visibility", "visible");
      draw.cursor.setAttribute("transform", `translate(${draw.x(b).toFixed(1)} 0)`);
      draw.dot.setAttribute("cy", draw.y(isNum(total[b]) ? total[b] : 0).toFixed(1));
    }
    $.vDay.setAttribute("aria-valuenow", String(b - day.i0));
    $.vDay.setAttribute("aria-valuetext", `${at}${clock}, Anlage ${fmtKw(total[b])}`);
  }

  /** Zurück auf jetzt. */
  _pvScrubEnd() {
    const $ = this.$;
    if (this._pvScrubAt === null || !$) return;
    this._pvScrubAt = null;
    $.vTiles.classList.remove("past");
    $.vTilesHead.textContent = "Paneele jetzt";
    this._renderPv();
    this._pvDayIdle();
  }

  /** Maus: Darüberfahren zeigt frühere Werte. Finger und Stift: nach dem Aufsetzen, bis zum Loslassen. */
  _pvDayPointer(e) {
    const day = this._pvDay;
    if (!day) return;
    if (e.type === "pointerdown") {
      if (e.button > 0) return;
      this._pvDayDrag = e.pointerId;
      this.$.vDay.setPointerCapture?.(e.pointerId);
    } else if (e.pointerType !== "mouse" && this._pvDayDrag !== e.pointerId) {
      return;
    }
    const box = this.$.vDayPlot.getBoundingClientRect();
    if (!box.width) return;
    this._pvScrubTo(pvDayIndex(day, day.set.t0, day.set.step, (e.clientX - box.left) / box.width));
  }

  _pvDayRelease(e) {
    const dragging = this._pvDayDrag === e.pointerId;
    if (e.type === "pointerleave" && dragging) return; // noch gefangen, das Ende kommt mit pointerup
    if (dragging) this._pvDayDrag = null;
    // mit der Maus zurück auf jetzt erst beim Verlassen der Zeitleiste
    if (e.pointerType === "mouse" && e.type === "pointerup") return;
    this._pvScrubEnd();
  }

  /** Tastatur: Pfeile je 5 Minuten, Bild auf/ab je Stunde, Pos1/Ende, Escape zurück auf jetzt. */
  _pvDayKey(e) {
    const day = this._pvDay;
    if (!day) return;
    if (e.key === "Escape") {
      this._pvScrubEnd();
      return;
    }
    const i = this._pvScrubAt === null ? day.last : Math.round((this._pvScrubAt - day.set.t0) / day.set.step);
    const hour = Math.round(3600e3 / day.set.step);
    const to = { ArrowLeft: i - 1, ArrowDown: i - 1, ArrowRight: i + 1, ArrowUp: i + 1,
      PageDown: i - hour, PageUp: i + hour, Home: day.i0, End: day.last }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    this._pvScrubTo(to);
  }

  /** Je String: Optimierer und MPPT nebeneinander, jetzt und am gezeigten Tag. */
  _renderPvCompare(v) {
    const t = this._pvToday;
    const day = nameOf(dayWord(this._pv48?.day ?? Date.now(), Date.now(), true));
    const rows = v.strings.map((s) => {
      const m = s.mppt ? v.mppt[s.mppt - 1] : null;
      const inv = m ? m.p : v.strings.length === 1 ? v.total : null;
      const dev = isNum(s.power) && inv > 50 ? s.power / inv - 1 : null;
      const tToday = t?.strings?.[s.name ?? ""];
      return h("tr", {},
        h("td", {}, s.name ? `String ${s.name}` : "Ohne String"),
        h("td", {}, m ? `MPPT ${m.k}` : v.strings.length === 1 ? "gesamt" : "–"),
        h("td", {}, fmtW(s.power)), h("td", {}, fmtW(inv)),
        h("td", {}, isNum(dev) ? `${dev >= 0 ? "+" : "−"}${fmtPct(Math.abs(dev))}` : "–"),
        h("td", {}, isNum(s.vout) && s.power > 0 ? `${nf0.format(s.vout)} V` : "–"),
        h("td", {}, m && isNum(m.v) ? `${nf0.format(m.v)} V` : "–"),
        h("td", {}, tToday ? fmtKwh(tToday.tigo) : "–"), h("td", {}, tToday ? fmtKwh(tToday.inv) : "–"));
    });
    this.$.vCompare.replaceChildren(
      h("table", {},
        h("thead", {}, h("tr", {}, ["String", "Eingang", "Optimierer", "Wechselrichter", "Unterschied",
          "Spannung Optimierer", "Spannung MPPT", `${day} Optimierer`, `${day} Wechselrichter`].map((x) => h("th", {}, x)))),
        h("tbody", {}, rows)));
  }

  /** Ertrag je Paneel am gezeigten Tag, mit Anteil am Median im String. */
  _renderPvRank(v) {
    const nodes = [];
    const fromGrid = this._pvToday?.panels || {};
    const past = Boolean(this._pv48) && this._pv48.day !== null; // die Tageszähler der Optimierer zeigen nur heute
    const kwh2 = new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    for (const s of v.strings) {
      const values = s.members.map((p) => ({ label: p.label, kwh: (past ? null : p.today) ?? fromGrid[p.label] ?? null }));
      const mediane = pvMediane(s.flaechen, (label) => values.find((x) => x.label === label).kwh);
      const max = Math.max(0.001, ...values.map((x) => x.kwh ?? 0));
      for (const g of s.flaechen) {
        const kopf = [v.strings.length > 1 && (s.name ? `String ${s.name}` : "Ohne String"), g.name || (s.flaechen.length > 1 && "Übrige Paneele")].filter(Boolean);
        if (kopf.length) nodes.push(h("p", { class: "rank-head" }, kopf.join(" · ")));
        const zeilen = values.filter((x) => g.panels.includes(x.label));
        nodes.push(h("div", { class: "prank", style: `--rows:${Math.ceil(zeilen.length / 2)}` }, zeilen.map((x) => {
          const med = mediane.get(x.label);
          const ratio = med > 0 && isNum(x.kwh) ? x.kwh / med : null;
          const weak = med >= 0.05 && isNum(ratio) && ratio < PV_LIMITS.weakRatio;
          return h("div", { class: `prow${weak ? " weak" : ""}` },
            h("span", {}, x.label),
            h("div", { class: "rank-bar" }, h("i", { class: weak ? "k-warn" : "k-pv", style: `width:${Math.max(0.5, ((x.kwh ?? 0) / max) * 100).toFixed(1)}%` })),
            h("b", {}, isNum(x.kwh) ? `${kwh2.format(x.kwh)} kWh` : "–"),
            h("small", {}, isNum(ratio) ? `${fmtPct(ratio)}${weak ? " ↓" : ""}` : ""));
        })));
      }
    }
    const geteilt = v.strings.some((s) => s.flaechen.some((g) => g.name));
    this.$.vRank.replaceChildren(...nodes,
      h("p", { class: "foot" }, `Prozent: Anteil am Median der Paneele im selben String${geteilt ? " und auf derselben Dachfläche" : ""}. Ein Pfeil markiert Paneele unter 90 %.`));
  }

  /* ------------------------------------------------------- Daten für PV */

  /** 48 Stunden bis zum Ende des gezeigten Tages, bei „7 Tage“ dazu die Woche. */
  async _loadPv(force = false) {
    if (!this._snap || !this._hass?.callWS) return;
    await this._pvEnsureLayout(force);
    if (!this._pvConfigured()) {
      this._renderPv();
      return;
    }
    const day = this._day;
    const metrics = this._pvView === "panels" ? [this._pvMetric] : [];
    // die Zeitleiste braucht die Messgröße der Kacheln, auch wenn der Verlauf etwas anderes zeigt
    const tile = this._pvTileMetric !== "power" ? [this._pvTileMetric] : [];
    try {
      this._cfg = this._snap = await this._hass.callWS({ type: `${DOMAIN}/config` }); // Herkunft kann wechseln
      const set = await this._pvSet(48, 300e3, "5minute", [...new Set([...metrics, ...tile])], day);
      const week = this._pvRange === 168 ? await this._pvSet(168, 3600e3, "hour", metrics, day) : null;
      const past = day === null ? null : { day, ...(await this._pvCounters(day)) };
      if (day !== this._day) return; // inzwischen ein anderer Tag gewählt
      this._pv48 = set;
      this._pvToday = this._pvDayFrom(set);
      this._pvWeek = week;
      this._pvPast = past;
    } catch (err) {
      this.$.vSub.textContent = `Die PV-Daten konnten nicht geladen werden: ${err?.message || err}`;
    }
    this._renderPv();
    this._drawPv();
    this._drawPvDay();
    if (Date.now() - (this._pvFindAt || 0) > 30 * 60000) this._pvAnalysisLoad().then(() => this._renderPvFindings());
  }

  async _pvLoadWeek() {
    const day = this._day;
    this.$.vPlots.classList.add("loading");
    let week = null;
    try {
      week = await this._pvSet(168, 3600e3, "hour", this._pvView === "panels" ? [this._pvMetric] : [], day);
    } catch (_err) {
      week = null;
    }
    this.$.vPlots.classList.remove("loading");
    if (day !== this._day) return;
    this._pvWeek = week;
    this._drawPv();
  }

  /** Lädt die gewählte Messgröße der Paneele nach, wenn sie im Raster noch fehlt. */
  async _pvLoadMetric() {
    const set = this._pvRange === 168 ? this._pvWeek : this._pv48;
    if (!set || this._pvView !== "panels" || set.panels[this._pvMetric]) return;
    this.$.vPlots.classList.add("loading");
    try {
      await this._pvLoadPanelMetric(set, this._pvMetric);
    } catch (err) {
      this.$.vPlots.replaceChildren(h("p", { class: "empty" }, `Die Werte der Paneele konnten nicht geladen werden: ${err?.message || err}`));
    } finally {
      this.$.vPlots.classList.remove("loading");
    }
  }

  /** Eine Messgröße aller Paneele ins Raster set laden. */
  async _pvLoadPanelMetric(set, metric) {
    const panels = this._pvLayout?.panels || [];
    const ids = panels.map((p) => p.entities[metric]).filter(Boolean);
    const grids = await this._grids(ids, set.t0, set.t1, set.step, set.n, set.period);
    set.panels[metric] = new Map(panels.map((p) => [p.label, grids[p.entities[metric]] || new Array(set.n).fill(null)]));
  }

  /** Entitäten des Wechselrichters, deren Verlauf geladen wird; die Karte fürs Dashboard lädt weniger. */
  _pvQuellen() {
    return this._snap.entities;
  }

  /**
   * Raster für Wechselrichter und Optimierer bis zum Ende des Tages day (null: heute, bis jetzt).
   * metrics: weitere Messgrößen der Paneele außer der Leistung.
   */
  async _pvSet(hours, step, period, metrics = [], day = this._day) {
    const cfg = this._pvQuellen();
    const { t0, t1, n } = dayWindow(day, hours, step, Date.now());
    const inv = { total: cfg.ent_pv_power };
    for (const k of [1, 2]) {
      inv[`p${k}`] = cfg[`ent_mppt${k}_power`];
      inv[`v${k}`] = cfg[`ent_mppt${k}_voltage`];
      inv[`i${k}`] = cfg[`ent_mppt${k}_current`];
    }
    const panels = this._pvLayout?.panels || [];
    const want = new Set(["power", ...metrics]);
    if (inv.v1 || inv.v2) want.add("voltage_out");
    const ids = [...new Set([...Object.values(inv), ...panels.flatMap((p) => [...want].map((m) => p.entities[m]))].filter(Boolean))];
    const grids = await this._grids(ids, t0, t1, step, n, period);
    const pick = (id, kind) => (id && grids[id]
      ? grids[id].map((v) => (v === null ? null : kind === "power" ? v * this._powerFactor(id) : v)) : null);
    const set = { t0, t1, n, step, period, day, at: Date.now(), inv: {}, panels: {} };
    for (const [key, id] of Object.entries(inv)) set.inv[key] = pick(id, key === "total" || key.startsWith("p") ? "power" : null);
    for (const k of [1, 2]) {
      const v = set.inv[`v${k}`];
      const i = set.inv[`i${k}`];
      if (!set.inv[`p${k}`] && v && i) set.inv[`p${k}`] = v.map((x, b) => (isNum(x) && isNum(i[b]) ? x * i[b] : null));
    }
    if (!set.inv.total && (set.inv.p1 || set.inv.p2)) {
      set.inv.total = new Array(n).fill(null).map((_x, b) => {
        const parts = [set.inv.p1?.[b], set.inv.p2?.[b]].filter(isNum);
        return parts.length ? parts.reduce((x, y) => x + y, 0) : null;
      });
    }
    for (const m of want) {
      set.panels[m] = new Map(panels.map((p) => [p.label, pick(p.entities[m], m === "power" ? "power" : null) || new Array(n).fill(null)]));
    }
    return set;
  }

  /** Der Tag des Rasters ab Mitternacht: Spitze, Energie je Paneel, je String und gesamt aus dem 5-Minuten-Raster. */
  _pvDayFrom(set) {
    const i0 = Math.max(0, Math.round(((set.day ?? midnightOf(Date.now())) - set.t0) / set.step));
    const factor = set.step / 3.6e9;
    const sum = (arr) => {
      if (!arr) return null;
      let total = 0;
      let known = false;
      for (let b = i0; b < set.n; b++) if (isNum(arr[b])) { total += arr[b] * factor; known = true; }
      return known ? total : null;
    };
    let peak = null;
    const source = set.inv.total || this._pvTigoSum(set, null);
    for (let b = i0; b < set.n; b++) {
      if (isNum(source?.[b]) && source[b] > 0 && (!peak || source[b] > peak.w)) peak = { w: source[b], t: set.t0 + (b + 0.5) * set.step };
    }
    const powers = set.panels.power || new Map();
    const panels = {};
    for (const [label, arr] of powers) panels[label] = sum(arr);
    const strings = {};
    for (const s of this._pvStrings()) {
      const inv = s.mppt ? set.inv[`p${s.mppt}`] : this._pvStrings().length === 1 ? set.inv.total : null;
      const tigo = s.panels.map((label) => panels[label]).filter(isNum);
      strings[s.name ?? ""] = { tigo: tigo.length ? tigo.reduce((x, y) => x + y, 0) : null, inv: sum(inv) };
    }
    const all = Object.values(panels).filter(isNum);
    return { peak, panels, strings, inv: sum(set.inv.total), tigo: all.length ? all.reduce((x, y) => x + y, 0) : null };
  }

  /** Summe der Optimierer je Raster, für einen String (Labels) oder alle (null). */
  _pvTigoSum(set, labels, metric = "power") {
    const map = set.panels[metric];
    if (!map || !map.size) return null;
    const arrays = [...map.entries()].filter(([label]) => !labels || labels.includes(label)).map(([, arr]) => arr);
    if (!arrays.length) return null;
    return new Array(set.n).fill(null).map((_x, b) => {
      const vals = arrays.map((arr) => arr[b]).filter(isNum);
      return vals.length ? vals.reduce((x, y) => x + y, 0) : null;
    });
  }

  _drawPv() {
    const host = this.$?.vPlots;
    const full = this._pvRange === 168 ? this._pvWeek : this._pv48;
    if (!host || !full || this._tab !== "history") return;
    const from = this._pvRange === 24 ? dayFrom(full) : 0;
    const keep = full.n - from;
    const cut = (arr) => (arr ? arr.slice(from) : null);
    const g = { t0: full.t0 + from * full.step, t1: full.t1, n: keep, step: full.step };
    const any = (arr) => Boolean(arr && arr.some((v) => v !== null));
    const last = (arr) => arr?.findLast((v) => v !== null) ?? null;
    const hasTigo = Boolean(this._pvLayout?.panels?.length);
    if (this._pvView === "panels" && hasTigo) {
      this._drawPvPanels(host, full, g, cut);
      return;
    }
    const strings = this._pvStrings();
    const fmtV = (x) => `${nf0.format(x)} V`;
    const fmtA = (x) => `${nf1.format(x)} A`;
    const line = (vals, cls, name, fmt, extra = {}) => ({ vals, cls, kind: "line", name, fmt, value: fmt(last(vals)), ...extra });
    const plots = [];
    const total = cut(full.inv.total);
    const tigo = cut(this._pvTigoSum(full, null));
    if (any(total) || any(tigo)) {
      plots.push({ title: "Leistung in Watt", height: 170, zero: true, series: [
        any(total) && line(total, "s-pv", this._pvHasInverter() ? "Wechselrichter" : "PV-Anlage", fmtW, { kind: "area" }),
        any(tigo) && line(tigo, "s-ink", "Optimierer", fmtW, { thin: true }),
      ].filter(Boolean) });
    }
    const volt = [];
    const amp = [];
    for (const k of [1, 2]) {
      const cls = k === 1 ? "s-return" : "s-store";
      const v = cut(full.inv[`v${k}`]);
      const i = cut(full.inv[`i${k}`]);
      if (any(v)) volt.push(line(v, cls, `MPPT ${k}`, fmtV));
      if (any(i)) amp.push(line(i, cls, `MPPT ${k}`, fmtA));
      const s = strings.find((x) => x.mppt === k);
      const vout = s ? cut(this._pvTigoSum(full, s.panels, "voltage_out")) : null;
      if (any(v) && any(vout)) {
        volt.push(line(vout, "s-ink", `Optimierer${s.name ? ` String ${s.name}` : ""}`, fmtV, { thin: true, dash: true }));
      }
    }
    const sumNote = volt.some((sr) => sr.cls === "s-ink") ? "Optimierer: Summe der Ausgangsspannungen" : "";
    if (volt.length) plots.push({ title: "Spannung in Volt", note: sumNote, height: 120, series: volt });
    if (amp.length) plots.push({ title: "Strom in Ampere", height: 100, zero: true, series: amp });
    if (!plots.length) {
      host.replaceChildren(h("p", { class: "empty" }, "Für diesen Zeitraum liegen noch keine PV-Daten vor."));
      return;
    }
    const tips = plots.flatMap((plot) => plot.series);
    this._stack(host, g, plots, (i) => {
      const lines = tips.map((sr) => [sr.cls, sr.name, isNum(sr.vals[i]) ? sr.fmt(sr.vals[i]) : "–"]);
      if (isNum(total?.[i]) && isNum(tigo?.[i]) && total[i] > 50) {
        lines.push(["s-outdoor", "Unterschied", `${tigo[i] >= total[i] ? "+" : "−"}${fmtPct(Math.abs(tigo[i] / total[i] - 1))}`]);
      }
      return lines;
    });
  }

  _drawPvPanels(host, full, g, cut) {
    const metric = PV_METRICS.find((m) => m.key === this._pvMetric) || PV_METRICS[0];
    const map = full.panels[metric.key];
    if (!map) {
      host.replaceChildren(h("p", { class: "empty" }, "Die Werte der Paneele werden geladen."));
      return;
    }
    const strings = this._pvStrings();
    const series = [];
    const rows = [...map.entries()].map(([label, arr]) => [label, cut(arr)]);
    const med = new Array(g.n).fill(null).map((_x, b) => median(rows.map(([, arr]) => arr[b])));
    for (const [label, arr] of rows) {
      if (!this._pvSel.has(label) && arr.some(isNum)) series.push({ vals: arr, cls: "s-faint", kind: "line", thin: true });
    }
    if (med.some(isNum)) series.push({ vals: med, cls: "s-outdoor", kind: "line", dash: true, name: strings.length > 1 || strings.some((s) => s.flaechen.length > 1) ? "Median aller Paneele" : "Median", value: metric.fmt(med.findLast(isNum)) });
    const picked = [...this._pvSel.entries()].sort((a, b) => a[1] - b[1]);
    for (const [label, slot] of picked) {
      const arr = rows.find(([l]) => l === label)?.[1];
      if (arr) series.push({ vals: arr, cls: `s-p${slot}`, kind: "line", name: label, value: metric.fmt(arr.findLast(isNum)) });
    }
    if (!series.length) {
      host.replaceChildren(h("p", { class: "empty" }, "Für diesen Zeitraum liegen noch keine Werte der Paneele vor."));
      return;
    }
    this._stack(host, g, [{ title: `${metric.label} je Paneel in ${metric.unit}`, height: 260, zero: metric.key !== "temperature", series }], (i) => {
      const lines = [];
      if (picked.length) {
        for (const [label, slot] of picked) {
          const arr = rows.find(([l]) => l === label)?.[1];
          lines.push([`s-p${slot}`, label, isNum(arr?.[i]) ? metric.fmt(arr[i]) : "–"]);
        }
      } else {
        const known = rows.filter(([, arr]) => isNum(arr[i]));
        if (known.length) {
          const hi = known.reduce((a, b) => (b[1][i] > a[1][i] ? b : a));
          const lo = known.reduce((a, b) => (b[1][i] < a[1][i] ? b : a));
          lines.push(["s-ink", `höchster: ${hi[0]}`, metric.fmt(hi[1][i])], ["s-ink", `niedrigster: ${lo[0]}`, metric.fmt(lo[1][i])]);
        }
      }
      lines.push(["s-outdoor", "Median", isNum(med[i]) ? metric.fmt(med[i]) : "–"]);
      return lines;
    });
  }

  /** Auswertung der letzten 7 Tage aus Stundenwerten der Statistik; für PV und Übersicht. */
  async _pvAnalysisLoad() {
    if (!this._snap || !this._hass?.callWS) return [];
    this._pvFindAt = Date.now();
    await this._pvEnsureLayout();
    const cfg = this._snap.entities;
    const panels = this._pvLayout?.panels || [];
    if (!panels.length && !this._pvHasInverter() && !cfg.ent_pv_power) {
      this._pvFind = [];
      return this._pvFind;
    }
    // Sieben Kalendertage: heute und die sechs Tage davor
    const step = 3600e3;
    const now = Date.now();
    const first = new Date(now);
    first.setHours(0, 0, 0, 0);
    first.setDate(first.getDate() - 6);
    const t0 = first.getTime();
    const n = Math.ceil((now - t0) / step);
    const t1 = t0 + n * step;
    const strings = this._pvStrings();
    const invIds = { total: cfg.ent_pv_power, p1: cfg.ent_mppt1_power, p2: cfg.ent_mppt2_power,
      v1: cfg.ent_mppt1_voltage, i1: cfg.ent_mppt1_current, v2: cfg.ent_mppt2_voltage, i2: cfg.ent_mppt2_current };
    const ids = [...new Set([...Object.values(invIds),
      ...panels.flatMap((p) => [p.entities.power, p.entities.temperature])].filter(Boolean))];
    let stats = {};
    try {
      stats = await this._hass.callWS({
        type: "recorder/statistics_during_period", start_time: new Date(t0).toISOString(),
        end_time: new Date(t1).toISOString(), statistic_ids: ids, period: "hour", types: ["mean", "min", "max"],
      }) || {};
    } catch (_err) {
      stats = {};
    }
    const grid = (id, type, kind) => {
      if (!id || !stats[id]?.length) return null;
      const factor = kind === "power" ? this._powerFactor(id) : 1;
      return rowsToGrid(stats[id].filter((r) => isNum(r[type])).map((r) => [new Date(r.start).getTime(), r[type] * factor]), t0, step, n);
    };
    const inv = {};
    for (const [key, id] of Object.entries(invIds)) inv[key] = grid(id, "mean", key === "total" || key.startsWith("p") ? "power" : null);
    for (const k of [1, 2]) {
      if (!inv[`p${k}`] && inv[`v${k}`] && inv[`i${k}`]) inv[`p${k}`] = inv[`v${k}`].map((x, b) => (isNum(x) && isNum(inv[`i${k}`][b]) ? x * inv[`i${k}`][b] : null));
    }
    if (!inv.total && (inv.p1 || inv.p2)) {
      inv.total = new Array(n).fill(null).map((_x, b) => {
        const parts = [inv.p1?.[b], inv.p2?.[b]].filter(isNum);
        return parts.length ? parts.reduce((x, y) => x + y, 0) : null;
      });
    }
    const analysis = pvAnalysis({
      t0, step, n,
      panels: panels.map((p) => ({
        label: p.label, string: p.string,
        power: grid(p.entities.power, "mean", "power") || new Array(n).fill(null),
        powerMin: grid(p.entities.power, "min", "power"),
        tempMax: grid(p.entities.temperature, "max"),
      })),
      strings: strings.map((s) => ({ ...s, inv: s.mppt ? inv[`p${s.mppt}`] : strings.length === 1 ? inv.total : null })),
      total: inv.total,
    });
    let faults = null;
    if (cfg.ent_inv_status) {
      try {
        const eps = episodes(await this._history(cfg.ent_inv_status, t0, now), (raw) => inverterStatus(raw)?.fault, t0, now);
        faults = { count: eps.length, minutes: eps.reduce((sum, e) => sum + (e.end - e.start), 0) / 60000 };
      } catch (_err) {
        faults = null;
      }
    }
    this._pvFind = pvFindings(analysis, faults);
    return this._pvFind;
  }

  _renderPvFindings() {
    const list = this._pvFind;
    this.$.vFind.replaceChildren(...(list
      ? this._findingsNodes(list, "Grundlage: die letzten 7 Tage aus den Stundenwerten der Statistik von Home Assistant. Median: der mittlere Wert der Paneele im selben String. Die Schwellen stehen in der Anleitung.")
      : [h("p", { class: "empty" }, "Die Auswertung wird geladen.")]));
  }

  /* ---------------------------------------------------------------- Ertrag */

  async _loadErtrag() {
    if (!this._hass?.callWS || this._ertragBusy) return;
    if (this._ertrag && Date.now() - this._ertragAt < 300e3) return this._renderErtrag();
    this._ertragBusy = true;
    try {
      this._ertrag = await this._hass.callWS({ type: `${DOMAIN}/ertrag` });
      this._ertragAt = Date.now();
    } catch (err) {
      this.$.mBody.replaceChildren(h("p", { class: "note error" }, `Ertrag nicht geladen: ${err?.message || err}`));
      return;
    } finally {
      this._ertragBusy = false;
    }
    this._renderErtrag();
  }

  _renderErtrag() {
    const e = this._ertrag;
    const href = `/config/integrations/integration/${DOMAIN}`;
    const nav = (ev) => {
      ev.preventDefault();
      history.pushState(null, "", href);
      window.dispatchEvent(new CustomEvent("location-changed"));
    };
    if (!e) return;
    if (!e.preise) {
      this.$.mBody.replaceChildren(h("section", {}, h("h2", {}, "Ertrag"),
        h("p", { class: "reason" }, "Für Ersparnis und Amortisation fehlen die Strompreise. "),
        h("p", { class: "note" }, "Einstellungen → Azzurro Solar → Konfigurieren → „Strompreise und Ersparnis“. ", h("a", { href, onclick: nav }, "Öffnen"))));
      return;
    }
    const now = Date.now();
    const kurve = ertragKurve(e.monate, e.startwert);
    const nodes = [];

    // Amortisation
    const am = h("section", {});
    if (e.kosten > 0) {
      const p = Math.max(0, Math.min(100, e.prozent ?? 0));
      const fertig = (e.rest ?? 1) <= 0;
      am.append(
        h("h2", {}, "Amortisation"),
        h("p", { class: "headline" }, fertig ? "Abbezahlt" : h("span", {}, h("em", {}, `${(e.prozent ?? 0).toLocaleString("de-DE", { maximumFractionDigits: 1 })} %`), " abbezahlt")),
        h("div", { class: "meter", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(p) }, h("i", { style: `width:${p}%` })),
        h("dl", { class: "facts" },
          h("div", {}, h("dt", {}, "Erspart"), h("dd", {}, fmtEuro(e.gesamt))),
          h("div", {}, h("dt", {}, "Anschaffung"), h("dd", {}, fmtEuro(e.kosten))),
          h("div", {}, h("dt", {}, "Noch offen"), h("dd", {}, fmtEuro(e.rest))),
          h("div", {}, h("dt", {}, "Voraussichtlich abbezahlt"),
            h("dd", {}, fertig ? "erreicht" : e.voraussichtlich ? fmtMonat(e.voraussichtlich) : "–",
              h("small", {}, fertig ? "" : e.voraussichtlich ? bisText(e.voraussichtlich, now) : "noch kein volles Jahr Ersparnis")))),
        h("p", { class: "foot" }, `Prognose: Ersparnis der letzten 365 Tage (${fmtEuro(e.letzte_365)}) gleichmäßig fortgeschrieben, zu den heutigen Preisen. Steigt der Strompreis, geht es schneller.`));
    } else {
      am.append(h("h2", {}, "Amortisation"),
        h("p", { class: "note" }, "Anschaffungskosten fehlen: Einstellungen → Azzurro Solar → Konfigurieren → „Strompreise und Ersparnis“. ", h("a", { href, onclick: nav }, "Öffnen")));
    }
    nodes.push(am);

    // Verlauf der Ersparnis mit Prognose
    if (kurve.length) {
      nodes.push(h("section", {}, h("h2", {}, "Ersparnis seit Inbetriebnahme"), this._ertragPlot(kurve, e, now)));
    }

    // Kennzahlen
    nodes.push(h("section", {}, h("h2", {}, "Ersparnis"),
      h("dl", { class: "facts" },
        h("div", {}, h("dt", {}, "Heute"), h("dd", {}, fmtEuro(e.heute))),
        h("div", {}, h("dt", {}, "Dieses Jahr"), h("dd", {}, fmtEuro(e.jahr))),
        h("div", {}, h("dt", {}, "Letzte 365 Tage"), h("dd", {}, fmtEuro(e.letzte_365))),
        h("div", {}, h("dt", {}, "Preis jetzt"),
          h("dd", {}, e.preis ? `${(e.preis.bezug * 100).toLocaleString("de-DE", { maximumFractionDigits: 2 })} ct` : "–",
            h("small", {}, e.preis ? `Bezug, Vergütung ${(e.preis.verguetung * 100).toLocaleString("de-DE", { maximumFractionDigits: 2 })} ct` : ""))))));

    const num = (v, unit = "") => (v === null || v === undefined ? "–" : `${Math.round(v).toLocaleString("de-DE")}${unit}`);
    const diff = (jetzt, vorher) => {
      const d = prozentDiff(jetzt, vorher);
      return d === null ? "kein Vorjahr erfasst" : `Vorjahr ${num(vorher, " kWh")}, ${d > 0 ? "+" : ""}${d} %`;
    };
    const fact = (label, value, small) => h("div", {}, h("dt", {}, label), h("dd", {}, value, small ? h("small", {}, small) : null));
    const optionen = h("p", { class: "note" }, "In den Optionen unter „Anlagenleistung, Akku und Wallbox“ eintragen. ", h("a", { href, onclick: nav }, "Öffnen"));

    // Vergleich mit dem Vorjahr
    const vj = e.vorjahr || {};
    if (vj.jahr || vj.monat) {
      const reihe = vorjahrMonate(e.monate, 12);
      nodes.push(h("section", {}, h("h2", {}, "Vergleich mit dem Vorjahr"),
        h("dl", { class: "facts" },
          vj.monat ? fact("Dieser Monat bis heute", num(vj.monat.erzeugung, " kWh"), diff(vj.monat.erzeugung, vj.monat.erzeugung_vorjahr)) : null,
          vj.jahr ? fact("Dieses Jahr bis heute", num(vj.jahr.erzeugung, " kWh"), diff(vj.jahr.erzeugung, vj.jahr.erzeugung_vorjahr)) : null,
          vj.jahr ? fact("Ersparnis dieses Jahr", fmtEuro(vj.jahr.euro), vj.jahr.euro_vorjahr === null ? "kein Vorjahr erfasst" : `Vorjahr bis heute ${fmtEuro(vj.jahr.euro_vorjahr)}`) : null),
        reihe.some((r) => r.vorjahr !== null) ? this._vorjahrPlot(reihe) : null));
    }

    // Stromkosten mit und ohne PV
    const alle = ertragSumme(e.monate);
    const diesesJahr = ertragSumme((e.monate || []).filter((m) => m.monat.startsWith(String(new Date(now).getFullYear()))));
    if (alle.ohne_pv_euro !== null) {
      nodes.push(h("section", {}, h("h2", {}, "Stromkosten mit und ohne PV"),
        h("dl", { class: "facts" },
          fact("Ohne PV dieses Jahr", fmtEuro(diesesJahr.ohne_pv_euro), `${num(diesesJahr.verbrauch_kwh, " kWh")} Verbrauch zum Bezugspreis`),
          fact("Mit PV dieses Jahr", fmtEuro(diesesJahr.mit_pv_euro), "Bezug minus Vergütung"),
          fact("Ohne PV seit Beginn", fmtEuro(alle.ohne_pv_euro), alle.voll.ohne_pv_euro ? "" : "nur Monate mit Netzzähler"),
          fact("Mit PV seit Beginn", fmtEuro(alle.mit_pv_euro))),
        h("p", { class: "foot" }, "Verbrauch = Eigenverbrauch + Netzbezug, mit Akku abzüglich Laden und zuzüglich Entladen. Ohne PV wäre alles zum Bezugspreis gekauft worden.")));
    }

    // Anteile von Akku und Wallbox
    const anteil = h("section", {}, h("h2", {}, "Akku und Wallbox"));
    const facts = h("dl", { class: "facts" });
    if (e.akku) {
      facts.append(
        fact("Akku dieses Jahr", fmtEuro(diesesJahr.akku_euro), `${num(diesesJahr.akku_entladen_kwh, " kWh")} entladen`),
        fact("Akku seit Beginn", fmtEuro(alle.akku_euro), e.kosten > 0 && alle.akku_euro ? `${(alle.akku_euro / (e.gesamt || 1) * 100).toLocaleString("de-DE", { maximumFractionDigits: 0 })} % der Ersparnis` : ""));
    }
    if (e.wallbox) {
      const klein = (z) => [z.wallbox_kwh ? `${Math.round((z.wallbox_solar_kwh / z.wallbox_kwh) * 100)} % von ${num(z.wallbox_kwh, " kWh")}` : "",
        z.wallbox_solar_euro ? `Wert ${fmtEuro(z.wallbox_solar_euro)}` : ""].filter(Boolean).join(", ");
      facts.append(
        fact("Wallbox mit Sonne dieses Jahr", num(diesesJahr.wallbox_solar_kwh, " kWh"), klein(diesesJahr)),
        fact("Wallbox mit Sonne seit Beginn", num(alle.wallbox_solar_kwh, " kWh"), klein(alle)));
    }
    const ersatz = Object.entries(e.ersatz || {});
    if (ersatz.length) {
      nodes.push(h("p", { class: "note" },
        `${Object.values(e.ersatz_grund || {}).includes("fehlt") ? "Den gewählten Netzzähler gibt es nicht, vermutlich wurde er umbenannt; bitte neu wählen." : "Der Netzzähler hat keine Statistik (meist fehlt dem Sensor die Einheit kWh oder state_class „total_increasing“)."} Solar rechnet deshalb ${ersatz.map(([q]) => (q === "einspeisung" ? "Einspeisung" : "Netzbezug")).join(" und ")} mit den Zählern des Wechselrichters.`));
    }
    if ((e.ohne_statistik || []).length) {
      nodes.push(h("p", { class: "note error" },
        `Ohne Zählerstatistik: ${e.ohne_statistik.join(", ")}. Diese Werte fehlen in der Rechnung. Gewählt werden müssen Gesamtzähler in kWh mit state_class „total_increasing“ (unter Entwicklerwerkzeuge → Statistik zu sehen). `,
        h("a", { href, onclick: nav }, "Optionen öffnen")));
    }
    if (e.akku || e.wallbox) {
      anteil.append(facts, h("p", { class: "foot" },
        "Akku: Entladen × Bezugspreis − Laden × Vergütung (geladen wird aus PV, das wäre sonst eingespeist worden). Wallbox: je Stunde der Anteil des Verbrauchs, der aus der Anlage kam, mal Bezugspreis; eine Schätzung."));
    } else {
      anteil.append(h("p", { class: "reason" }, "Noch keine Zähler für Akku und Wallbox gewählt."), optionen);
    }
    nodes.push(anteil);

    // Jahre
    const jahre = ertragJahre(e.monate, e.kwp);
    if (jahre.length) {
      const spalten = ["Jahr", "Erzeugung", ...(e.kwp > 0 ? ["je kWp"] : []), "Eigenverbr.", "Einspeisung", "Quote", "Autarkie", "Ersparnis"];
      nodes.push(h("section", {}, h("h2", {}, "Je Jahr"),
        h("div", { class: "years-wrap" }, h("table", { class: "years" },
          h("thead", {}, h("tr", {}, spalten.map((t) => h("th", {}, t)))),
          h("tbody", {}, jahre.slice().reverse().map((j) => h("tr", {},
            h("td", {}, j.monate < 12 ? `${j.jahr}*` : j.jahr),
            h("td", {}, num(j.erzeugung, " kWh")),
            e.kwp > 0 ? h("td", {}, num(j.jeKwp)) : null,
            h("td", {}, num(j.eigen, " kWh")), h("td", {}, num(j.einspeisung, " kWh")),
            h("td", {}, j.quote === null ? "–" : `${j.quote.toLocaleString("de-DE")} %`),
            h("td", {}, j.autarkie === null ? "–" : `${j.autarkie.toLocaleString("de-DE")} %`), h("td", {}, fmtEuro(j.euro))))))),
        h("p", { class: "foot" }, `* Jahr nicht vollständig erfasst. ${e.kwp > 0 ? `Je kWp: Erzeugung ÷ ${e.kwp.toLocaleString("de-DE")} kWp; in Süddeutschland sind 900 bis 1.100 kWh im Jahr üblich. ` : ""}Quote: Anteil der Erzeugung, der im Haus oder im Akku blieb. Autarkie: Anteil des Verbrauchs, der aus der Anlage kam.`),
        e.kwp > 0 ? null : h("p", { class: "note" }, "Für den Ertrag je kWp die Anlagenleistung eintragen. ", h("a", { href, onclick: nav }, "Optionen öffnen"))));
    }
    this.$.mBody.replaceChildren(...nodes);
  }

  /**
   * Hülle mit Ablesung um ein Diagramm im Ertrag. x(i) und at(px) rechnen in der Breite W der
   * Zeichnung; lines(i) liefert [Überschrift, [[Name, Wert]]]. Nach dem Neuzeichnen bleibt sie stehen.
   */
  _moneyRead(key, svg, n, W, { x, at, lines }) {
    const cross = h("div", { class: "cross" });
    const tip = h("div", { class: "tip" });
    const host = h("div", { class: "money-read" }, svg, cross, tip);
    const scale = () => (host.clientWidth || W) / W;
    const before = (this._moneyHosts ??= {})[key];
    host.readoutAt = before?.readoutAt ?? null;
    host.readoutY = before?.readoutY ?? null;
    this._moneyHosts[key] = host;
    // erst messen, wenn das Diagramm im Dokument steht
    requestAnimationFrame(() => bindReadout(host, {
      g: { n, t0: 0, step: 1 }, tip, x: (i) => x(i) * scale(), at: (px) => at(px / scale()),
      show: (i) => {
        const [when, rows] = lines(i);
        const left = x(i) * scale();
        cross.style.display = "block";
        cross.style.left = `${left}px`;
        tip.replaceChildren(h("div", { class: "when" }, when),
          ...rows.map(([name, value]) => h("div", { class: "line" }, h("span", {}, name), h("b", {}, value))));
        tip.style.display = "block";
        const tw = tip.offsetWidth;
        tip.style.left = `${left + 14 + tw > host.clientWidth ? Math.max(0, left - 14 - tw) : left + 14}px`;
      },
      hide: () => { cross.style.display = "none"; tip.style.display = "none"; },
    }));
    return host;
  }

  _vorjahrPlot(reihe) {
    const W = Math.max(300, Math.min(1000, (this.$.mBody.clientWidth || 640) - 44)), H = 170, L = 46, R = 8, T = 10, B = 24;
    const max = Math.max(1, ...reihe.flatMap((r) => [r.kwh ?? 0, r.vorjahr ?? 0])) * 1.1;
    const slot = (W - L - R) / reihe.length;
    const bw = Math.max(3, Math.min(16, slot * 0.34));
    const y = (v) => T + (1 - v / max) * (H - T - B);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Erzeugung je Monat gegen das Vorjahr" });
    for (const v of niceTicks(0, max, 3)) {
      svg.append(s("line", { class: "grid", x1: L, x2: W - R, y1: y(v), y2: y(v) }),
        s("text", { class: "tick", x: L - 6, y: y(v) + 4, "text-anchor": "end" }, v.toLocaleString("de-DE")));
    }
    reihe.forEach((r, i) => {
      const cx = L + slot * (i + 0.5);
      if (r.vorjahr !== null) svg.append(s("rect", { class: "vj", x: cx - bw - 1, y: y(r.vorjahr), width: bw, height: y(0) - y(r.vorjahr), rx: 2 }));
      if (r.kwh !== null) svg.append(s("rect", { class: "nj", x: cx + 1, y: y(r.kwh), width: bw, height: y(0) - y(r.kwh), rx: 2 }));
      const mo = Number(r.monat.slice(5));
      if (slot >= 22 || i % 2 === 0) svg.append(s("text", { class: "tick", x: cx, y: H - 6, "text-anchor": "middle" }, MONATE[mo - 1].slice(0, 3)));
    });
    const read = this._moneyRead("vorjahr", svg, reihe.length, W, {
      x: (i) => L + slot * (i + 0.5),
      at: (px) => (px < L || px > W - R ? null : Math.min(reihe.length - 1, Math.floor((px - L) / slot))),
      lines: (i) => {
        const m = reihe[i];
        const kwh = (v) => (v === null ? "–" : `${Math.round(v).toLocaleString("de-DE")} kWh`);
        const d = prozentDiff(m.kwh, m.vorjahr);
        return [fmtMonat(m.monat), [["dieses Jahr", kwh(m.kwh)], ["Vorjahr", kwh(m.vorjahr)],
          ...(d === null ? [] : [["Unterschied", `${d > 0 ? "+" : ""}${d} %`]])]];
      },
    });
    return h("div", { class: "money-plot" }, read,
      h("p", { class: "plot-title" }, h("span", { class: "key nj" }, "dieses Jahr"), h("span", { class: "key vj" }, "Vorjahr"), "Erzeugung je Monat in kWh"));
  }

  _ertragPlot(kurve, e, now) {
    // Breite wie der Platz, damit die Schrift auf dem Handy nicht schrumpft
    const W = Math.max(300, Math.min(1000, (this.$.mBody.clientWidth || 640) - 44)), H = 230, L = 58, R = 12, T = 12, B = 26;
    const i0 = monatIndex(kurve[0].monat);
    const iNow = monatIndex(kurve[kurve.length - 1].monat);
    const zielIdx = e.kosten > 0 && e.voraussichtlich && (e.rest ?? 0) > 0 ? Math.min(monatIndex(e.voraussichtlich), iNow + 12 * 30) : null;
    const i1 = Math.max(iNow + 1, zielIdx ?? 0, i0 + 12);
    const yMax = Math.max(e.kosten || 0, kurve[kurve.length - 1].kum, 1) * 1.08;
    const x = (i) => L + ((i - i0) / (i1 - i0)) * (W - L - R);
    const y = (v) => T + (1 - v / yMax) * (H - T - B);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Aufaddierte Ersparnis je Monat mit Prognose" });
    for (const v of niceTicks(0, yMax, 4)) {
      svg.append(s("line", { class: "grid", x1: L, x2: W - R, y1: y(v), y2: y(v) }),
        s("text", { class: "tick", x: L - 6, y: y(v) + 4, "text-anchor": "end" }, `${v.toLocaleString("de-DE")} €`));
    }
    const jahre = Math.ceil((i1 - i0) / 12);
    const perYear = (W - L - R) / Math.max(1, jahre);
    const stepJ = perYear >= 44 ? 1 : perYear >= 22 ? 2 : perYear >= 11 ? 4 : 8;
    for (let yr = Math.ceil(i0 / 12); yr * 12 <= i1; yr += 1) {
      if (yr % stepJ) continue;
      svg.append(s("text", { class: "tick", x: x(yr * 12), y: H - 6, "text-anchor": "middle" }, String(yr)));
    }
    // Kurve: Stand jeweils am Monatsende
    const pts = [[x(i0), y(e.startwert || 0)], ...kurve.map((k) => [x(monatIndex(k.monat) + 1), y(k.kum)])];
    const d = pts.map(([px, py], i) => `${i ? "L" : "M"}${px.toFixed(1)},${py.toFixed(1)}`).join("");
    svg.append(s("path", { class: "area", d: `${d}L${pts[pts.length - 1][0].toFixed(1)},${y(0)}L${pts[0][0].toFixed(1)},${y(0)}Z` }),
      s("path", { class: "kum", d }));
    const [lx, ly] = pts[pts.length - 1];
    if (e.kosten > 0) {
      svg.append(s("line", { class: "ziel", x1: L, x2: W - R, y1: y(e.kosten), y2: y(e.kosten) }),
        s("text", { class: "label", x: L + 6, y: y(e.kosten) - 6 }, `Anschaffung ${fmtEuro(e.kosten)}`));
      if (zielIdx !== null) {
        svg.append(s("path", { class: "prog", d: `M${lx.toFixed(1)},${ly.toFixed(1)}L${x(zielIdx + 0.5).toFixed(1)},${y(e.kosten).toFixed(1)}` }),
          s("circle", { class: "dot", cx: x(zielIdx + 0.5), cy: y(e.kosten), r: 4 }),
          s("text", { class: "label", x: Math.min(x(zielIdx + 0.5), W - R), y: y(e.kosten) + 16, "text-anchor": "end" }, fmtMonat(e.voraussichtlich)));
      }
    }
    svg.append(s("circle", { class: "dot", cx: lx, cy: ly, r: 4 }));
    const at = (i) => x(monatIndex(kurve[i].monat) + 1);
    const read = this._moneyRead("kurve", svg, kurve.length, W, {
      x: at,
      at: (px) => (px < L || px > W - R ? null // rechts vom letzten Monat: der letzte
        : kurve.reduce((best, _k, i) => (Math.abs(at(i) - px) < Math.abs(at(best) - px) ? i : best), 0)),
      lines: (i) => [fmtMonat(kurve[i].monat), [["im Monat", fmtEuro(kurve[i].euro)], ["insgesamt", fmtEuro(kurve[i].kum)]]],
    });
    return h("div", { class: "money-plot" }, read,
      h("p", { class: "foot" }, "Linie: Ersparnis aufaddiert, je Monat mit den Preisen, die damals galten. Gestrichelt: Prognose bis zur Amortisation."));
  }

  /* ---------------------------------------------------------- PV-Export */

  async _buildPvFile(range, created, say, token) {
    await this._pvEnsureLayout();
    const snap = this._snap;
    const cfg = snap.entities;
    const step = range.step;
    const t1 = Math.ceil(created / step) * step;
    const t0 = t1 - range.hours * 3600e3;
    const n = Math.round((t1 - t0) / step);
    const panels = this._pvLayout?.panels || [];
    const strings = this._pvStrings();
    const power = (id) => this._powerFactor(id);
    const sysPlan = [
      ["wr_pv_leistung_w", cfg.ent_pv_power, "W", "mean", power],
      ...[1, 2].flatMap((k) => [
        [`wr_mppt${k}_leistung_w`, cfg[`ent_mppt${k}_power`], "W", "mean", power],
        [`wr_mppt${k}_spannung_v`, cfg[`ent_mppt${k}_voltage`], "V", "mean"],
        [`wr_mppt${k}_strom_a`, cfg[`ent_mppt${k}_current`], "A", "mean"],
      ]),
      ["wr_netzfrequenz_hz", cfg.ent_grid_frequency, "Hz", "mean"],
      ["wr_erzeugung_heute_kwh", cfg.ent_pv_energy_today, "kWh", "state"],
      ["wr_hausverbrauch_heute_kwh", cfg.ent_load_energy_today, "kWh", "state"],
      ["wr_netzbezug_heute_kwh", cfg.ent_import_energy_today, "kWh", "state"],
      ["wr_einspeisung_heute_kwh", cfg.ent_export_energy_today, "kWh", "state"],
    ];
    const metricIds = panels.flatMap((p) => PV_PANEL_METRICS.map(([key]) => p.entities[key])).filter(Boolean);
    const meanIds = [...new Set([...sysPlan.filter((x) => x[3] === "mean").map((x) => x[1]), ...metricIds].filter(Boolean))];
    const stateIds = [...new Set(sysPlan.filter((x) => x[3] === "state").map((x) => x[1]).filter(Boolean))];
    say(`Lade Statistik für ${meanIds.length + stateIds.length} Sensoren …`);
    const statGrids = async (ids, type) => {
      if (!ids.length) return {};
      const stats = await this._hass.callWS({
        type: "recorder/statistics_during_period", start_time: new Date(t0).toISOString(),
        end_time: new Date(t1).toISOString(), statistic_ids: ids, period: range.period, types: [type],
      }) || {};
      const out = {};
      let done = 0;
      for (const id of ids) {
        const rows = (stats[id] || []).filter((r) => isNum(r[type])).map((r) => [new Date(r.start).getTime(), r[type]]);
        if (rows.length) {
          out[id] = rowsToGrid(rows, t0, step, n);
        } else {
          say(`Lade Verlauf ${++done}: ${id}`);
          out[id] = stepSeries(await this._history(id, t0, created), t0, step, n, created);
        }
        if (token !== this._exportToken) return null;
      }
      return out;
    };
    const means = await statGrids(meanIds, "mean");
    if (!means) return null;
    const states = await statGrids(stateIds, "state");
    if (!states) return null;
    const value = (id, kind, factorFn) => {
      const arr = (kind === "state" ? states : means)[id];
      if (!id || !arr) return new Array(n).fill(null);
      const f = factorFn ? factorFn(id) : 1;
      return arr.map((v) => (v === null ? null : v * f));
    };
    const system = sysPlan.map(([name, id, unit, kind, factorFn]) => ({ name, entity: id, unit, values: value(id, kind, factorFn) }));
    for (const k of [1, 2]) {
      const p = system.find((c) => c.name === `wr_mppt${k}_leistung_w`);
      const v = system.find((c) => c.name === `wr_mppt${k}_spannung_v`).values;
      const i = system.find((c) => c.name === `wr_mppt${k}_strom_a`).values;
      if (!p.entity && v.some(isNum) && i.some(isNum)) {
        p.values = v.map((x, b) => (isNum(x) && isNum(i[b]) ? x * i[b] : null));
        p.entity = "Spannung × Strom";
      }
    }
    let statusText = new Array(n).fill(null);
    const faultsByDay = {};
    if (cfg.ent_inv_status) {
      say("Lade Status des Wechselrichters …");
      const rows = await this._history(cfg.ent_inv_status, t0, created);
      if (token !== this._exportToken) return null;
      statusText = stepText(rows, t0, step, n, created).map((raw) => inverterStatus(raw)?.text ?? null);
      for (const e of episodes(rows, (raw) => inverterStatus(raw)?.fault, t0, created)) {
        for (let t = e.start; t < e.end;) {
          const d = new Date(t);
          d.setHours(24, 0, 0, 0);
          const end = Math.min(e.end, d.getTime());
          d.setDate(d.getDate() - 1);
          faultsByDay[d.getTime()] = (faultsByDay[d.getTime()] ?? 0) + Math.round((end - t) / 60000);
          t = end;
        }
      }
    }
    system.push({ name: "wr_status", entity: cfg.ent_inv_status, values: statusText });
    const panelValues = panels.map((p) => ({
      label: p.label, string: p.string, entities: p.entities,
      values: Object.fromEntries(PV_PANEL_METRICS.map(([key]) => [key, value(p.entities[key], "mean", key === "power" ? power : null)])),
    }));
    const sumOf = (list) => new Array(n).fill(null).map((_x, b) => {
      const vals = list.map((p) => p.values.power[b]).filter(isNum);
      return vals.length ? vals.reduce((x, y) => x + y, 0) : null;
    });
    if (panels.length) {
      system.push({ name: "tigo_summe_w", entity: "Summe der Optimierer", unit: "W", values: sumOf(panelValues) });
      if (strings.length > 1) {
        for (const s of strings) {
          system.push({ name: `tigo_string_${s.name ?? "ohne"}_w`, entity: `Summe String ${s.name ?? "ohne"}`, unit: "W",
            values: sumOf(panelValues.filter((p) => s.panels.includes(p.label))) });
        }
      }
    }
    const col = (name) => system.find((c) => c.name === name)?.values;
    const total = col("wr_pv_leistung_w").some(isNum) ? col("wr_pv_leistung_w")
      : new Array(n).fill(null).map((_x, b) => {
        const parts = [col("wr_mppt1_leistung_w")[b], col("wr_mppt2_leistung_w")[b]].filter(isNum);
        return parts.length ? parts.reduce((x, y) => x + y, 0) : null;
      });
    say("Werte aus …");
    const analysis = pvAnalysis({
      t0, step, n,
      panels: panelValues.map((p) => ({ label: p.label, string: p.string, power: p.values.power, tempMax: p.values.temperature })),
      strings: strings.map((s) => ({ ...s, inv: s.mppt ? col(`wr_mppt${s.mppt}_leistung_w`) : strings.length === 1 ? total : null })),
      total: total.some(isNum) ? total : null,
    });
    // Tageswerte der Zähler: Zunahme je Tag aus der Langzeitstatistik
    const counters = {};
    const counterIds = {
      pv: cfg.ent_pv_energy_total || cfg.ent_pv_energy_today,
      load: cfg.ent_load_energy_total || cfg.ent_load_energy_today,
      imp: cfg.ent_import_energy_total || cfg.ent_import_energy_today,
      exp: cfg.ent_export_energy_total || cfg.ent_export_energy_today,
    };
    const dayIds = [...new Set(Object.values(counterIds).filter(Boolean))];
    if (dayIds.length) {
      try {
        const stats = await this._hass.callWS({
          type: "recorder/statistics_during_period", start_time: new Date(analysis.days[0] ?? t0).toISOString(),
          end_time: new Date(t1).toISOString(), statistic_ids: dayIds, period: "day", types: ["change"],
        }) || {};
        for (const [key, id] of Object.entries(counterIds)) {
          if (!id || !stats[id]) continue;
          const unit = String(this._hass.states?.[id]?.attributes?.unit_of_measurement || "").toLowerCase();
          const f = { wh: 0.001, mwh: 1000 }[unit] || 1;
          counters[key] = Object.fromEntries(stats[id].filter((r) => isNum(r.change)).map((r) => {
            const d = new Date(r.start);
            d.setHours(0, 0, 0, 0);
            return [d.getTime(), r.change * f];
          }));
        }
      } catch (_err) {
        // ohne Tageswerte der Zähler bleibt nur die aufsummierte Leistung
      }
    }
    const built = buildPvExport({
      version: snap.version, created, t0, step, n, system, panels: panelValues, analysis, counters, faultsByDay,
      settings: { tigo_string_mppt1: snap.settings.tigo_string_mppt1, tigo_string_mppt2: snap.settings.tigo_string_mppt2,
        zuordnung: strings.map((s) => `${s.name ?? "ohne"}=${s.mppt ? `MPPT ${s.mppt}` : "keiner"}`).join(" ") },
      entities: Object.fromEntries(PV_INVERTER_KEYS.map((key) => [key, cfg[key]])),
    });
    if (!panels.length) built.note = "Es wurden keine Tigo-Optimierer gefunden, die Tabellen der Paneele bleiben leer.";
    else if (!this._pvHasInverter()) built.note = "Für den Wechselrichter ist nichts hinterlegt, seine Spalten bleiben leer.";
    return built;
  }

  /* ------------------------------------------------------------- Export */

  _buildExportDialog() {
    const $ = this.$;
    this._pvExportRange = PV_EXPORT_RANGES[1];
    $.expStatus = h("p", { class: "dlg-status", role: "status" });
    $.expMake = h("button", { class: "solid", onclick: () => this._runExport() }, "Export erstellen");
    $.expSave = h("button", { class: "solid", hidden: true, onclick: () => this._saveExport() }, "Herunterladen");
    $.expShare = h("button", { class: "plain", hidden: true, onclick: () => this._shareExport() }, "Teilen");
    $.expExtra = h("p", {});
    $.expDialog = h("dialog", { "aria-labelledby": "exp-title" },
      h("h2", { id: "exp-title" }, "Daten exportieren"),
      h("p", {}, "Eine CSV-Datei mit vier Tabellen: Wechselrichter und Summe der Optimierer im Zeitraster, jedes Paneel im Zeitraster, Tageswerte je Paneel und Tageswerte der Anlage. Die Zuordnung der Sensoren steht im Kopf der Datei."),
      h("fieldset", {},
        h("legend", {}, "Zeitraum"),
        PV_EXPORT_RANGES.map((r) => h("label", {},
          h("input", {
            type: "radio", name: "exp-pv-range", checked: r === this._pvExportRange,
            onchange: () => { this._pvExportRange = r; this._resetExport(); },
          }),
          h("span", { class: "opt" }, r.label, h("span", { class: "sub" }, r.detail))))),
      $.expExtra,
      $.expStatus,
      h("div", { class: "dlg-actions" },
        h("button", { class: "plain", onclick: () => $.expDialog.close() }, "Schließen"),
        $.expShare, $.expSave, $.expMake));
    return $.expDialog;
  }

  _openExport() {
    if (!this._cfg) return;
    const panels = this._pvLayout?.panels?.length || 0;
    this.$.expExtra.textContent = panels
      ? `Enthalten sind ${panels} Optimierer mit Leistung, Spannung am Ein- und Ausgang, Strom, Temperatur und PWM.`
      : "Es wurden keine Tigo-Optimierer gefunden; exportiert wird nur der Wechselrichter.";
    this._resetExport();
    this.$.expDialog.showModal();
  }

  _resetExport() {
    const $ = this.$;
    this._export = null;
    this._exportToken = (this._exportToken || 0) + 1;
    $.expStatus.textContent = "";
    $.expStatus.classList.remove("error");
    $.expMake.hidden = false;
    $.expMake.disabled = false;
    $.expSave.hidden = true;
    $.expShare.hidden = true;
  }

  async _runExport() {
    const $ = this.$;
    const range = this._pvExportRange;
    const token = this._exportToken;
    const say = (text, error = false) => {
      if (token !== this._exportToken) return;
      $.expStatus.textContent = text;
      $.expStatus.classList.toggle("error", error);
    };
    $.expMake.disabled = true;
    const created = Date.now();
    let built;
    try {
      built = await this._buildPvFile(range, created, say, token);
    } catch (err) {
      say(`Der Export ist fehlgeschlagen: ${err?.message || err}`, true);
      $.expMake.disabled = false;
      return;
    }
    if (!built || token !== this._exportToken) return;
    if (!built.rows) {
      say("Für diesen Zeitraum ist noch nichts aufgezeichnet. Es gibt nichts zu exportieren.", true);
      $.expMake.disabled = false;
      return;
    }
    const stamp = isoLocal(created);
    const filename = `solar_pv_${stamp.slice(0, 10)}_${stamp.slice(11, 16).replace(":", "")}_${range.hours}h.csv`;
    const bytes = new Blob([built.csv]).size;
    const size = bytes > 1e6 ? `${nf1.format(bytes / 1e6)} MB` : `${nf0.format(Math.max(1, bytes / 1000))} kB`;
    this._export = { csv: built.csv, filename };
    const summary = `Fertig: ${nf0.format(built.rows)} Zeitpunkte, ${nf0.format(built.panelRows)} Zeilen für die Paneele, ${nf0.format(built.days)} Tage, ${size}.`;
    say(built.note ? `${summary} ${built.note}` : summary);
    $.expMake.hidden = true;
    $.expSave.hidden = false;
    let canShare = false;
    try {
      canShare = Boolean(navigator.canShare?.({ files: [new File([""], filename, { type: "text/csv" })] }));
    } catch (_err) {
      canShare = false;
    }
    $.expShare.hidden = !canShare;
  }

  _saveExport() {
    if (!this._export) return;
    const { csv, filename } = this._export;
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const link = h("a", { href: url, download: filename, hidden: true });
    this.shadowRoot.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    this.$.expStatus.textContent = `Gespeichert als ${filename}.`;
  }

  async _shareExport() {
    if (!this._export) return;
    const { csv, filename } = this._export;
    try {
      await navigator.share({ files: [new File([csv], filename, { type: "text/csv" })], title: "Solar Export" });
    } catch (err) {
      if (err?.name === "AbortError") return;
      this.$.expStatus.textContent = `Teilen hat nicht geklappt (${err?.message || err}). Nimm „Herunterladen“.`;
      this.$.expStatus.classList.add("error");
    }
  }
}

if (!customElements.get("solar-panel")) {
  customElements.define("solar-panel", SolarPanel);
}
