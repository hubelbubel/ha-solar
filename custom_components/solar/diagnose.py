"""Gemeinsamer Teil des Diagnose-Downloads aller eigenen Integrationen.

Die Datei soll für eine Fehlersuche reichen, ohne dass jemand Namen, Werte oder Protokolle von Hand
zusammensucht. Neben den Teilen der Integration enthält sie: Einrichtung, eigene Entitäten, gewählte
Entitäten (auch fehlende, mit ähnlichen Namen), Verlauf, Tagesstatistik, Automationen, die diese
Entitäten benutzen, und die Meldungen aus dem Systemprotokoll. Zugangsdaten, Adressen und Standort
sind geschwärzt. Ein Fehler in einem Teil steht im Ergebnis und verhindert den Download nicht.

Abschrift aus ``ha-integration-vorlage``; in allen Integrationen gleich, gemeinsam ändern.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import fields, is_dataclass
from datetime import date, datetime, timedelta
from difflib import get_close_matches
from enum import Enum
import inspect
import json
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

GESCHWAERZT = "**REDACTED**"
VERLAUF_STUNDEN = 48
VERLAUF_ENTITAETEN = 160
VERLAUF_WECHSEL = 300
"""So viele Wechsel einer Entität ohne Zahlenwerte stehen höchstens im Verlauf (die jüngsten)."""
STATISTIK_TAGE = 14
PROTOKOLL_MAX = 30
TEXT_MAX = 300
LISTE_MAX = 40

# Schlüssel, deren Wert nie in die Datei gehört
_GEHEIM = frozenset({
    "access_token", "api_key", "bssid", "client_secret", "email", "entity_picture",
    "gps_accuracy", "host", "ip", "ip_address", "latitude", "longitude", "mac", "mac_address",
    "password", "passwort", "secret", "ssid", "token", "user_id", "username", "webhook_id",
})  # fmt: skip
_MUSTER = (
    (re.compile(r"(?i)\b(token|authsig|access_token|api_key|password|passwort)=[^&\s\"']+"),
     rf"\1={GESCHWAERZT}"),
    (re.compile(r"://[^/\s:@]+:[^/\s@]+@"), f"://{GESCHWAERZT}@"),
    (re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"), GESCHWAERZT),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[a-z]{2,}\b"), GESCHWAERZT),
    (re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"), GESCHWAERZT),
    (re.compile(r"(?<![\w.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}"
                r"(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\w.]*\d)"), GESCHWAERZT),
)  # fmt: skip
_ENTITAET = re.compile(r"[a-z_]+\.[a-z0-9_]+")
_ENTITAET_IM_TEXT = re.compile(r"(?<![\w./])[a-z_]+\.[a-z0-9_]+(?![\w(])")
# Personen und Handys gehören nicht in die Datei, auch wenn eine Einstellung sie nennt
PRIVAT = frozenset({"calendar", "device_tracker", "notify", "person", "todo", "zone"})
_DOMAENEN = frozenset({
    "alarm_control_panel", "automation", "binary_sensor", "button", "camera", "climate", "cover",
    "event", "fan", "image", "input_boolean", "input_button", "input_datetime", "input_number",
    "input_select", "input_text", "light", "lock", "media_player", "number", "script", "select",
    "sensor", "switch", "text", "update", "vacuum", "valve", "water_heater", "weather",
})  # fmt: skip
# Aktionen wie „light.turn_on“ sehen in Konfigurationen aus wie Entitäten
_DIENSTE = frozenset({
    "close_cover", "decrement", "increment", "lock", "open", "open_cover", "play_media", "press",
    "reload", "select_option", "set_cover_position", "set_datetime", "set_hvac_mode", "set_options",
    "set_temperature", "set_value", "snapshot", "start", "stop", "stop_cover", "toggle", "trigger",
    "turn_off", "turn_on", "unlock",
})  # fmt: skip

# Ohne sinnvollen Verlauf
_OHNE_VERLAUF = frozenset({"automation", "button", "camera", "image", "script", "update"})

type Teil = Callable[[], Any]


def bereinigen(
    wert: Any, ersetzen: Mapping[str, str] | None = None, geheim: Iterable[str] = ()
) -> Any:
    """Schwärzt Geheimes und macht alles JSON-fähig. ``ersetzen``: Namen → Platzhalter."""
    schluessel = _GEHEIM | {g.casefold() for g in geheim}
    namen = {k.casefold(): v for k, v in (ersetzen or {}).items() if len(k.strip()) > 1}
    # Längste zuerst, damit „Anna Maria“ nicht als „Person 1 Maria“ stehen bleibt
    muster = (
        re.compile(
            r"(?<![^\W\d_])(?:"
            + "|".join(re.escape(n) for n in sorted(namen, key=len, reverse=True))
            + r")(?![^\W\d_])",
            re.IGNORECASE,
        )
        if namen
        else None
    )

    def text(roh: str, *, namen_auch: bool = True) -> str:
        for suche, ersatz in _MUSTER:
            roh = suche.sub(ersatz, roh)
        if muster is not None and namen_auch:
            roh = muster.sub(lambda m: namen.get(m.group().casefold(), GESCHWAERZT), roh)
        return roh

    def lauf(x: Any) -> Any:
        if isinstance(x, Enum):
            return lauf(x.value)
        if x is None or isinstance(x, bool | int | float):
            return x
        if isinstance(x, str):
            return text(x)
        if isinstance(x, datetime):
            return dt_util.as_local(x).isoformat(timespec="seconds")
        if isinstance(x, date):
            return x.isoformat()
        if is_dataclass(x) and not isinstance(x, type):
            return lauf({f.name: getattr(x, f.name) for f in fields(x)})
        if isinstance(x, Mapping):
            return {
                # Feldnamen bleiben, nur Entitäts-IDs als Schlüssel können Namen enthalten
                text(str(k), namen_auch="." in str(k)): GESCHWAERZT
                if str(k).casefold() in schluessel and v not in (None, "", [], {})
                else lauf(v)
                for k, v in x.items()
            }
        if isinstance(x, set | frozenset):
            return sorted((lauf(v) for v in x), key=str)
        if isinstance(x, list | tuple):
            return [lauf(v) for v in x]
        return text(str(x))

    return lauf(wert)


def kuerzen(wert: Any) -> Any:
    """Lange Texte und Listen in Attributen kürzen (Karten, Bilder, Prognosen)."""
    if isinstance(wert, str) and len(wert) > TEXT_MAX:
        return f"{wert[:TEXT_MAX]} … ({len(wert)} Zeichen)"
    if isinstance(wert, Mapping):
        return {k: kuerzen(v) for k, v in wert.items()}
    if isinstance(wert, list | tuple):
        kurz = [kuerzen(v) for v in wert[:LISTE_MAX]]
        return [*kurz, f"… ({len(wert)} Einträge)"] if len(wert) > LISTE_MAX else kurz
    return wert


async def _sicher(teil: Teil) -> Any:
    """Ergebnis eines Teils oder sein Fehler."""
    try:
        ergebnis = teil()
        return await ergebnis if inspect.isawaitable(ergebnis) else ergebnis
    except Exception as err:
        return {"fehler": f"{type(err).__name__}: {err}"}


def entitaeten_in(hass: HomeAssistant, wert: Any) -> list[str]:
    """Entitäts-IDs in Einstellungen, auch solche, die es nicht (mehr) gibt."""
    registry = er.async_get(hass)
    out: dict[str, None] = {}

    def lauf(x: Any) -> None:
        if isinstance(x, str):
            domain = x.split(".", 1)[0]
            if not _ENTITAET.fullmatch(x) or domain in PRIVAT:
                return
            if domain in _DOMAENEN or hass.states.get(x) or registry.async_get(x):
                out[x] = None
        elif isinstance(x, Mapping):
            for v in x.values():
                lauf(v)
        elif isinstance(x, list | tuple | set | frozenset):
            for v in x:
                lauf(v)

    lauf(wert)
    return list(out)


def entitaet(hass: HomeAssistant, entity_id: str) -> dict[str, Any]:
    """Alles über eine Entität: Zustand, Attribute, Herkunft, Gerät."""
    state = hass.states.get(entity_id)
    eintrag = er.async_get(hass).async_get(entity_id)
    out: dict[str, Any] = {"entity_id": entity_id}
    if state is not None:
        attribute = dict(state.attributes)
        out["name"] = attribute.pop("friendly_name", None)
        out["zustand"] = state.state
        out["einheit"] = attribute.pop("unit_of_measurement", None)
        out["geaendert"] = state.last_changed
        out["gemeldet"] = state.last_reported
        out["attribute"] = kuerzen(attribute)
    if eintrag is not None:
        out["plattform"] = eintrag.platform
        if eintrag.disabled_by is not None:
            out["deaktiviert"] = str(eintrag.disabled_by)
        geraet = dr.async_get(hass).async_get(eintrag.device_id) if eintrag.device_id else None
        if geraet is not None:
            out["geraet"] = " · ".join(
                str(t)
                for t in (
                    geraet.name_by_user or geraet.name,
                    getattr(geraet, "manufacturer", None),
                    getattr(geraet, "model", None),
                    getattr(geraet, "sw_version", None),
                )
                if t
            )
    if state is None and eintrag is None:
        out["fehlt"] = True
        domain, objekt = entity_id.split(".", 1)
        namen = [i.split(".", 1)[1] for i in hass.states.async_entity_ids(domain)]
        out["aehnlich"] = [f"{domain}.{n}" for n in get_close_matches(objekt, namen, 3, 0.6)]
    return out


def geraete_entitaeten(hass: HomeAssistant, device_id: str | None) -> list[str]:
    """Alle Entitäten eines Geräts, auch deaktivierte."""
    if not device_id:
        return []
    eintraege = er.async_entries_for_device(
        er.async_get(hass), device_id, include_disabled_entities=True
    )
    return sorted(e.entity_id for e in eintraege)


def nachbarn(hass: HomeAssistant, entity_ids: Iterable[str | None]) -> list[str]:
    """Alle Entitäten an den Geräten der genannten Entitäten."""
    registry = er.async_get(hass)
    out: dict[str, None] = {}
    for entity_id in entity_ids:
        if entity_id and (eintrag := registry.async_get(entity_id)):
            out.update(dict.fromkeys(geraete_entitaeten(hass, eintrag.device_id)))
    return list(out)


def _eigene(hass: HomeAssistant, entry: ConfigEntry[Any]) -> list[er.RegistryEntry]:
    eintraege = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    return sorted(eintraege, key=lambda e: e.entity_id)


def _eigene_zeilen(hass: HomeAssistant, entry: ConfigEntry[Any]) -> list[dict[str, Any]]:
    return [
        {
            "schluessel": str(e.unique_id).removeprefix(entry.entry_id).lstrip("_"),
            **entitaet(hass, e.entity_id),
        }
        for e in _eigene(hass, entry)
    ]


def _stunden(punkte: list[tuple[float, str]], ab: datetime, bis: datetime) -> list[str]:
    """Zahlenreihe: je Stunde vier Viertelstunden-Mittel, dazu kleinster und größter Wert."""
    viertel: dict[int, list[float]] = {}
    ende: dict[int, float | None] = {}
    for zeit, wert in punkte:
        i = max(0, int((zeit - ab.timestamp()) // 900))
        try:
            zahl: float | None = float(wert)
        except ValueError:
            zahl = None
        ende[i] = zahl
        if zahl is not None:
            viertel.setdefault(i, []).append(zahl)
    zeilen: list[str] = []
    letzter: float | None = None
    anzahl = int((bis - ab).total_seconds() // 900)
    for beginn in range(0, anzahl, 4):
        felder: list[str] = []
        alle: list[float] = []
        for i in range(beginn, min(beginn + 4, anzahl)):
            werte = viertel.get(i) or ([letzter] if i not in ende and letzter is not None else [])
            alle += werte
            felder.append(f"{sum(werte) / len(werte):.7g}" if werte else "–")
            letzter = ende.get(i, letzter)
        stunde = dt_util.as_local(ab + timedelta(minutes=15 * beginn))
        spanne = f" | {min(alle):.7g}…{max(alle):.7g}" if alle else ""
        zeilen.append(f"{stunde:%d.%m. %H:%M}  {' '.join(felder)}{spanne}")
    return zeilen


def _ist_zahl(wert: str) -> bool:
    try:
        float(wert)
    except ValueError:
        return False
    return True


async def _verlauf(hass: HomeAssistant, ids: list[str]) -> dict[str, Any]:
    if "recorder" not in hass.config.components:
        return {"hinweis": "Der Recorder läuft nicht"}
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415
    from homeassistant.components.recorder.history import (  # noqa: PLC0415
        get_significant_states,
    )

    bis = dt_util.utcnow()
    ab = (bis - timedelta(hours=VERLAUF_STUNDEN)).replace(minute=0, second=0, microsecond=0)

    def lesen(entity_id: str) -> list[str]:
        # Einzeln und verdichtet, damit auch eine große Datenbank wenig Speicher braucht
        reihe = get_significant_states(
            hass, ab, bis, [entity_id], significant_changes_only=False,
            minimal_response=True, no_attributes=True, compressed_state_format=True,
        ).get(entity_id, [])  # fmt: skip
        punkte: list[tuple[float, str]] = []
        for z in reihe:
            if isinstance(z, State):
                punkte.append((z.last_updated.timestamp(), z.state))
            else:
                punkte.append((float(z.get("lu") or z.get("lc") or 0), str(z["s"])))
        if any(_ist_zahl(w) for _, w in punkte):
            return _stunden(punkte, ab, bis)
        return [
            f"{dt_util.as_local(dt_util.utc_from_timestamp(t)):%d.%m. %H:%M:%S}  {w}"
            for t, w in punkte[-VERLAUF_WECHSEL:]
        ]

    instanz = get_instance(hass)
    out: dict[str, Any] = {
        "hinweis": f"{VERLAUF_STUNDEN} h Ortszeit; Zahlen: Mittel je Viertelstunde | "
        "kleinster…größter Wert der Stunde, – ohne Wert; sonst jeder Wechsel"
    }
    if len(ids) > VERLAUF_ENTITAETEN:
        out["weggelassen"] = ids[VERLAUF_ENTITAETEN:]
    for entity_id in ids[:VERLAUF_ENTITAETEN]:
        out[entity_id] = await instanz.async_add_executor_job(lesen, entity_id)
    return out


async def _statistik(hass: HomeAssistant, ids: list[str]) -> dict[str, Any]:
    """Langzeitstatistik je Tag; zeigt auch, welche Entität gar keine hat."""
    if "recorder" not in hass.config.components:
        return {"hinweis": "Der Recorder läuft nicht"}
    from homeassistant.components.recorder import get_instance  # noqa: PLC0415
    from homeassistant.components.recorder.statistics import (  # noqa: PLC0415
        list_statistic_ids,
        statistics_during_period,
    )

    ab = dt_util.as_utc(dt_util.start_of_local_day() - timedelta(days=STATISTIK_TAGE - 1))

    def lesen() -> tuple[list[dict[str, Any]], Mapping[str, Any]]:
        meta = list_statistic_ids(hass, set(ids))
        tage = statistics_during_period(
            hass, ab, None, set(ids), "day", None, {"change", "max", "mean", "min", "state"}
        )
        return meta, tage

    meta, tage = await get_instance(hass).async_add_executor_job(lesen)
    out: dict[str, Any] = {
        "hinweis": f"Tageswerte der letzten {STATISTIK_TAGE} Tage aus der Langzeitstatistik"
    }
    for m in meta:
        sid = m["statistic_id"]
        out[sid] = {
            "einheit": m.get("statistics_unit_of_measurement"),
            "summe": m.get("has_sum"),
            "tage": [
                f"{dt_util.as_local(dt_util.utc_from_timestamp(z['start'])):%d.%m.}  "
                + " ".join(
                    f"{name} {z[feld]:.8g}"
                    for feld, name in (
                        ("change", "Zuwachs"),
                        ("state", "Stand"),
                        ("mean", "Mittel"),
                        ("min", "min"),
                        ("max", "max"),
                    )
                    if z.get(feld) is not None
                )
                for z in tage.get(sid, [])
            ],
        }
    out["ohne_statistik"] = [i for i in ids if i.startswith("sensor.") and i not in out]
    return out


def genannte_entitaeten(objekt: Any) -> set[str]:
    """Entitäten einer Automation oder eines Skripts, auch die nur in Vorlagen genannten.

    Home Assistant kennt über ``referenced_entities`` nur Auslöser, Bedingungen und Ziele.
    """
    roh = json.dumps(getattr(objekt, "raw_config", None), default=str, ensure_ascii=False)
    im_text = {
        i
        for i in _ENTITAET_IM_TEXT.findall(roh)
        if i.split(".", 1)[0] in _DOMAENEN and i.split(".", 1)[1] not in _DIENSTE
    }
    return im_text | set(getattr(objekt, "referenced_entities", None) or ())


def _automationen(hass: HomeAssistant, ids: Iterable[str]) -> list[dict[str, Any]]:
    """Automationen und Skripte, die eine der Entitäten nennen, mit ihrer Konfiguration."""
    gesucht = list(dict.fromkeys(ids))
    treffer: list[tuple[str, Any, list[str]]] = []
    for domain in ("automation", "script"):
        komponente: Any = hass.data.get(domain)
        for objekt in getattr(komponente, "entities", ()):
            genannt = genannte_entitaeten(objekt)
            if benutzt := [i for i in gesucht if i in genannt]:
                treffer.append((objekt.entity_id, objekt, benutzt))
    out = []
    for name, objekt, entitaeten in sorted(treffer, key=lambda t: t[0]):
        state = hass.states.get(name)
        out.append(
            {
                "entity_id": name,
                "name": state and state.attributes.get("friendly_name"),
                "zustand": state and state.state,
                "zuletzt": state and state.attributes.get("last_triggered"),
                "benutzt": entitaeten,
                "konfiguration": bereinigen(
                    getattr(objekt, "raw_config", None),
                    geheim=("chat_id", "code", "phone", "pin"),
                ),
            }
        )
    return out


def _protokoll(hass: HomeAssistant, suche: Iterable[str]) -> Any:
    """Warnungen und Fehler aus dem Systemprotokoll, auch die des Panels im Browser."""
    speicher = getattr(hass.data.get("system_log"), "records", None)
    if speicher is None:
        return {"hinweis": "Das Systemprotokoll läuft nicht"}
    worte = tuple(suche)
    out = []
    for e in speicher.to_list():
        alles = " ".join((e["name"], str(e["source"]), str(e["message"]), e["exception"]))
        # „… has not been tested by Home Assistant“ steht bei jeder eigenen Integration
        if e["name"] == "homeassistant.loader" or not any(w in alles for w in worte):
            continue
        out.append(
            {
                "zeit": dt_util.utc_from_timestamp(e["timestamp"]),
                "zuerst": dt_util.utc_from_timestamp(e["first_occurred"]),
                "anzahl": e["count"],
                "stufe": e["level"],
                "logger": e["name"],
                "quelle": e["source"],
                "meldung": [m[:1000] for m in e["message"]],
                "ausnahme": e["exception"][-3000:],
            }
        )
    return out[:PROTOKOLL_MAX]


async def async_diagnose(
    hass: HomeAssistant,
    entry: ConfigEntry[Any],
    version: str,
    teile: Mapping[str, Teil],
    *,
    quellen: Callable[[], Iterable[str | None]] | None = None,
    protokoll: Iterable[str] = (),
    ersetzen: Mapping[str, str] | None = None,
    geheim: Iterable[str] = (),
) -> dict[str, Any]:
    """Stellt die Datei zusammen.

    ``teile``: Abschnitte der Integration, nur bei geladenem Eintrag gerechnet. ``quellen``: weitere
    Entitäten neben denen aus den Einstellungen. ``protokoll``: weitere Suchworte neben der Domain.
    """
    unter = [
        {"titel": s.title, "art": s.subentry_type, "data": dict(s.data)}
        for s in getattr(entry, "subentries", {}).values()
    ]
    geladen = entry.state is ConfigEntryState.LOADED
    out: dict[str, Any] = {
        "version": version,
        "erstellt": dt_util.now(),
        "zeitzone": hass.config.time_zone,
        "ha_zustand": hass.state,
        "eintrag": {
            "titel": entry.title,
            "zustand": entry.state,
            "grund": entry.reason,
            "schema": f"{entry.version}.{entry.minor_version}",
            "angelegt": entry.created_at,
            "geaendert": entry.modified_at,
        },
        "entry": dict(entry.data),
        "options": dict(entry.options),
    }
    if unter:
        out["untereintraege"] = unter
    if geladen:
        for name, teil in teile.items():
            out[name] = await _sicher(teil)
        aktualisierung = getattr(entry.runtime_data, "last_exception", None)
        if aktualisierung is not None:
            # Der Fehler bleibt nach der nächsten guten Abfrage stehen
            out["letzter_fehler"] = {
                "text": f"{type(aktualisierung).__name__}: {aktualisierung}",
                "behoben": getattr(entry.runtime_data, "last_update_success", None),
            }

    eigene = [e.entity_id for e in _eigene(hass, entry)]
    gewaehlt = entitaeten_in(hass, [entry.data, entry.options, [u["data"] for u in unter]])
    if quellen is not None and geladen:
        weitere = await _sicher(lambda: list(quellen()))
        if isinstance(weitere, list):
            gewaehlt += entitaeten_in(hass, weitere)
        else:
            out["quellen_fehler"] = weitere
    gewaehlt = [i for i in dict.fromkeys(gewaehlt) if i not in set(eigene)]
    # Erst die Quellen, dann eigene; was es nicht (mehr) als Zustand gibt, kann Verlauf haben
    reihen = [
        i
        for i in (*gewaehlt, *(e for e in eigene if hass.states.get(e) is not None))
        if i.split(".", 1)[0] not in _OHNE_VERLAUF
    ]
    out["eigene_entitaeten"] = await _sicher(lambda: _eigene_zeilen(hass, entry))
    out["gewaehlte_entitaeten"] = await _sicher(lambda: [entitaet(hass, i) for i in gewaehlt])
    out["automationen"] = await _sicher(lambda: _automationen(hass, [*gewaehlt, *eigene]))
    out["protokoll"] = await _sicher(lambda: _protokoll(hass, (entry.domain, *protokoll)))
    out["statistik"] = await _sicher(lambda: _statistik(hass, reihen))
    out["verlauf"] = await _sicher(lambda: _verlauf(hass, reihen))
    ergebnis: dict[str, Any] = bereinigen(out, ersetzen, geheim)
    return ergebnis
