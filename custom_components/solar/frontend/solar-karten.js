/*
 * Solar – Karten für Dashboards von Home Assistant, ohne Build-Schritt.
 *
 * custom:solar-paneele-card: Kacheln je Optimierer wie im Panel, Zeitleiste über den Tag, Tage zurück und vor.
 *
 * Home Assistant lädt diese Datei auf jeder Seite (add_extra_js_url), deshalb bleibt sie klein: Das Panel
 * (solar-panel.js) kommt erst nach, wenn eine Karte wirklich gezeigt wird, unter derselben Adresse wie in der
 * Seitenleiste. Die Darstellung stammt vom Panel, hier steht nur, was auf dem Dashboard anders ist.
 */

const CARD = "solar-paneele-card";
const VIEW = "solar-paneele";
const METRICS = [["power", "Leistung (W)"], ["voltage_in", "Spannung (V)"], ["current", "Strom (A)"]];
const REFRESH_MS = 5 * 60000;

/** Einstellungen der Karte mit Standardwerten; Unbekanntes fällt auf den Standard zurück. */
export function kartenConfig(config) {
  const metric = config?.messgroesse;
  return {
    titel: String(config?.titel ?? "").trim() || "Paneele",
    messgroesse: METRICS.some(([key]) => key === metric) ? metric : "power",
    nurJetzt: config?.nur_jetzt === true,
  };
}

/** Uhrzeit als Minuten ab Mitternacht (Ortszeit). */
export function minutenVon(ms) {
  const d = new Date(ms);
  return d.getHours() * 60 + d.getMinutes();
}

/**
 * Raster, das ein früherer Tag zuerst zeigt: die zuletzt gewählte Uhrzeit (minuten), sonst die Spitze des Tages.
 * day: { i0, last, total, set: { t0, step, day } } wie die Zeitleiste im Panel. Immer innerhalb der Zeitleiste.
 */
export function startRaster(day, minuten = null) {
  if (minuten !== null) {
    const d = new Date(day.set.day);
    d.setMinutes(minuten); // über die Ortszeit, damit es auch an Tagen mit Zeitumstellung stimmt
    const i = Math.floor((d.getTime() - day.set.t0) / day.set.step);
    return Math.min(day.last, Math.max(day.i0, i));
  }
  let best = day.i0;
  for (let i = day.i0; i <= day.last; i++) if ((day.total[i] ?? -1) > (day.total[best] ?? -1)) best = i;
  return best;
}

/** Text unter dem Titel aus Zeitpunkt und Leistung der Anlage. */
export const untertitel = (wann, wert) => [wann, wert].filter((t) => t && t !== "–").join(" · ");

const CARD_STYLE = `
:host { display: block; min-height: 0; background: none; }
section { padding: 16px; border: 1px solid var(--ds-line); }
.head { display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
.head > a { flex: 1; min-width: 0; color: inherit; text-decoration: none; border-radius: 8px; }
.head h2 { margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.head small { display: block; min-height: 1.45em; overflow: hidden; color: var(--ink-2); font-size: 13px; font-variant-numeric: tabular-nums; text-overflow: ellipsis; white-space: nowrap; }
.head .seg { flex: none; flex-wrap: nowrap; }
.tile-grid { justify-content: center; }
.day { width: 100%; margin: 14px auto 0; }
.daybar { margin-top: 0; }
.daypick { justify-content: space-between; margin-bottom: 8px; }
.daypick .day-label { flex: 1; }
.day-step { width: 44px; height: 40px; }
.empty { padding: 4px 0 12px; }
:host([day-busy]) .daybar { pointer-events: none; }
`;

/** Baut die Ansicht auf der Klasse des Panels auf; m ist das geladene Modul solar-panel.js. */
export function paneeleKlasse(m) {
  const { SolarPanel, STYLE, h, nameOf, fmtKw } = m;
  return class SolarPaneele extends SolarPanel {
    constructor() {
      super();
      this._tab = "now"; // das Panel merkt sich seinen Reiter, die Karte zeigt immer die Kacheln
      this._conf = kartenConfig(null);
      this._uhr = null; // zuletzt gewählte Uhrzeit in Minuten, bleibt beim Durchspringen der Tage stehen
    }

    set config(config) {
      const before = this._conf;
      this._conf = kartenConfig(config);
      if (!this._built) return;
      this._applyConfig();
      if (before.messgroesse !== this._conf.messgroesse) this._pickMetric(this._conf.messgroesse);
      if (before.nurJetzt !== this._conf.nurJetzt) {
        if (this._conf.nurJetzt) this._setDay(null);
        if (this._cfg) this._loadPv();
      }
    }

    connectedCallback() {
      super.connectedCallback();
      if (!this._built) return;
      // Home Assistant hängt Karten beim Wechsel der Ansicht ab und wieder ein
      this._resize.observe(this.$.vDay);
      if (this._cfg && Date.now() - (this._loadedAt || 0) > REFRESH_MS) this._loadPv(true);
    }

    _build() {
      this._built = true;
      const $ = (this.$ = {});
      const nav = (e) => this._navigate(e);
      this._buildPv(`/config/integrations/integration/solar`, nav);
      $.kTitle = h("h2", {});
      $.kSub = h("small", {}, "Wird geladen.");
      $.kEmpty = h("p", { class: "empty", hidden: true });
      $.vTiles.classList.add("by-day");
      $.kDay = h("div", { class: "day" }, ($.kPick = this._buildDaypick()), $.vDay);
      this.shadowRoot.append(
        h("style", {}, STYLE + CARD_STYLE),
        h("section", {},
          h("div", { class: "head" }, h("a", { href: "/solar?tab=now", title: "Solar öffnen", onclick: nav }, $.kTitle, $.kSub), $.vTileMetric),
          $.vFault, $.kEmpty, $.vTiles, $.kDay),
      );
      this._resize = new ResizeObserver(() => this._drawPvDay());
      this._resize.observe($.vDay);
      this._applyConfig();
      this._pickMetric(this._conf.messgroesse);
      this._renderDay();
    }

    _applyConfig() {
      this.$.kTitle.textContent = this._conf.titel;
      this.$.kDay.hidden = this._conf.nurJetzt;
    }

    _pickMetric(metric) {
      const i = METRICS.findIndex(([key]) => key === metric);
      [...this.$.vTileMetric.children].forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
      this._pvSetTileMetric(metric);
    }

    /* ---------------------------------------------------------- Laden */

    async _loadPv(force = false) {
      if (!this._snap) return;
      this._loadedAt = Date.now();
      if (this._conf.nurJetzt) {
        await this._pvEnsureLayout(force);
        this._renderPv();
        return;
      }
      await super._loadPv(force);
    }

    /** Für die Zeitleiste reicht die Leistung der Anlage; Spannung und Strom nur, wenn sie daraus gerechnet wird. */
    _pvQuellen() {
      const all = this._snap.entities;
      return all.ent_pv_power ? { ent_pv_power: all.ent_pv_power } : all;
    }

    // Auswertung und Tageszähler zeigt nur das Panel
    async _pvAnalysisLoad() {}

    async _pvCounters() {
      return {};
    }

    /* ------------------------------------------------------- Anzeigen */

    _renderPv() {
      const $ = this.$;
      if (!this._cfg || !this._pvLayout) return;
      $.vFault.hidden = true;
      const found = this._pvLayout.panels.length > 0;
      $.vTiles.hidden = !found;
      $.vTileMetric.hidden = !found;
      $.kDay.hidden = !found || this._conf.nurJetzt;
      if (!found) {
        $.kSub.textContent = "";
        this._empty("Solar findet keine Optimierer. Gebraucht wird die Integration tigo_rs485.");
        return;
      }
      // ein früherer Tag bleibt bei seiner Uhrzeit, Live-Werte gibt es nur heute
      if (this._day !== null || this._pvScrubAt !== null) return;
      this._empty("");
      const v = this._pvLive();
      this._pvTodayKwh = v.pvToday ?? v.tigoToday;
      this._pvPaintTiles(v.strings);
      $.vTiles.classList.remove("past");
      $.kSub.textContent = untertitel("Jetzt", fmtKw(v.total));
      this._pvDayIdle();
    }

    _empty(text) {
      this.$.kEmpty.textContent = text;
      this.$.kEmpty.hidden = !text;
    }

    _layoutTiles() {
      super._layoutTiles();
      // Tageswähler und Zeitleiste so breit wie das Raster
      this.$.kDay.style.maxWidth = this.$.vDay.style.maxWidth;
    }

    _drawPvDay() {
      super._drawPvDay();
      const set = this._pv48;
      if (!set || set.day === null || set.day !== this._day) return;
      if (this._pvDay) {
        this._empty("");
        if (this._pvScrubAt === null) this._pvScrubTo(startRaster(this._pvDay, this._uhr));
        return;
      }
      this._pvPaintTiles(this._pvStrings().map((s) => ({ members: s.panels.map((label) => ({ label })), median: null })));
      this.$.kSub.textContent = nameOf(this._pvDayWord({ set }));
      this._empty("Für diesen Tag ist keine Leistung aufgezeichnet.");
    }

    _setDay(day) {
      const before = this._day;
      if (this._pvScrubAt !== null) this._uhr = minutenVon(this._pvScrubAt);
      super._setDay(day);
      if (this._day === before) return;
      this._pvScrubAt = null;
      this._renderPv();
    }

    _pvScrubTo(i) {
      super._pvScrubTo(i);
      if (this._pvScrubAt === null) return;
      this.$.kSub.textContent = untertitel(this.$.vDayWhen.textContent, this.$.vDayValue.textContent);
    }

    /** Loslassen führt heute zurück auf jetzt; an einem früheren Tag bleibt die Uhrzeit stehen. */
    _pvScrubEnd() {
      if (this._day === null) super._pvScrubEnd();
    }

    async _pvSetTileMetric(metric) {
      const repaint = () => {
        if (this._pvScrubAt === null || !this._pvDay) return;
        const { set } = this._pvDay;
        this._pvScrubTo(Math.round((this._pvScrubAt - set.t0) / set.step));
      };
      this._pvTileMetric = metric;
      repaint();
      await super._pvSetTileMetric(metric);
      repaint();
    }

    /** Tippen auf eine Kachel öffnet den Sensor des Paneels. */
    _togglePanel(label) {
      const entities = this._pvLayout?.panels.find((p) => p.label === label)?.entities || {};
      const entityId = entities[this._pvTileMetric] || entities.power;
      if (!entityId) return;
      this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }));
    }
  };
}

/* ---------------------------------------------------------------- Karte */

/** Lädt das Panel-Modul einmal, mit derselben Version in der Adresse wie die Seitenleiste. */
let loading = null;
function loadView() {
  loading ??= import(`./solar-panel.js${new URL(import.meta.url).search}`).then((m) => {
    if (!customElements.get(VIEW)) customElements.define(VIEW, paneeleKlasse(m));
  }).catch((err) => {
    loading = null; // beim nächsten Einhängen noch einmal versuchen
    throw err;
  });
  return loading;
}

function karte() {
  return class SolarPaneeleCard extends HTMLElement {
    static getStubConfig() {
      return {};
    }

    static getConfigForm() {
      const labels = { titel: "Titel", messgroesse: "Wert auf den Kacheln", nur_jetzt: "Nur aktuelle Werte" };
      return {
        schema: [
          { name: "titel", selector: { text: {} } },
          { name: "messgroesse", selector: { select: { mode: "dropdown", options: METRICS.map(([value, label]) => ({ value, label })) } } },
          { name: "nur_jetzt", selector: { boolean: {} } },
        ],
        computeLabel: (field) => labels[field.name],
        computeHelper: (field) => (field.name === "nur_jetzt" ? "Ohne Zeitleiste und ohne frühere Tage" : undefined),
      };
    }

    setConfig(config) {
      this._config = config;
      if (this._view) this._view.config = config;
    }

    set hass(hass) {
      this._hass = hass;
      if (this._view) this._view.hass = hass;
    }

    async connectedCallback() {
      if (this._view) return;
      try {
        await loadView();
      } catch (err) {
        this.textContent = `Solar konnte die Karte nicht laden: ${err?.message || err}`;
        return;
      }
      if (this._view) return;
      this._view = document.createElement(VIEW);
      this._view.config = this._config;
      if (this._hass) this._view.hass = this._hass;
      this.replaceChildren(this._view);
    }

    getCardSize() {
      return 10;
    }

    getGridOptions() {
      return { columns: 12, min_columns: 6, rows: "auto" };
    }
  };
}

/**
 * Erst anmelden, wenn das Frontend steht: Es ersetzt beim Start window.customElements,
 * vorher angemeldete Elemente gehen verloren.
 */
function register(waited = 0) {
  if (!customElements.get("home-assistant") && waited < 30000) {
    setTimeout(() => register(waited + 100), 100);
    return;
  }
  if (!customElements.get(CARD)) customElements.define(CARD, karte());
}

if (typeof window !== "undefined") {
  window.customCards = window.customCards || [];
  if (!window.customCards.some((c) => c.type === CARD)) {
    window.customCards.push({
      type: CARD,
      name: "Solar: Paneele",
      description: "Jedes Paneel an seinem Platz auf dem Dach, mit Zeitleiste über den Tag und früheren Tagen",
      preview: false,
      documentationURL: "https://github.com/hubelbubel/ha-solar",
    });
    register();
  }
}
