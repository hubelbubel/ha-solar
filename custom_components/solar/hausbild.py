"""Hausbild im Panel: welche Sensoren Netz, Akku und Auto zeigen.

Solange in den Optionen nichts gespeichert ist, gilt die Auswahl des Energy Hub, sonst
bekannte Namen aus der Anlage des Nutzers. So steht das Bild nach dem Update ohne Einrichtung.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    ENERGY_HUB_DOMAIN,
    HAUS_ENTITAETEN,
    HAUS_VORSCHLAG,
    HAUS_VORZEICHEN,
    OPT_HAUSBILD,
)


def _bekannt(hass: HomeAssistant, entity_id: str) -> bool:
    """Auch Entitäten, die beim Start von Home Assistant noch keinen Zustand haben."""
    return (
        hass.states.get(entity_id) is not None
        or er.async_get(hass).async_get(entity_id) is not None
    )


def auswahl(hass: HomeAssistant, options: Mapping[str, Any]) -> dict[str, Any]:
    """Felder des Schritts „Hausbild“: gespeichert, sonst vorgeschlagen."""
    if OPT_HAUSBILD in options:
        return {
            OPT_HAUSBILD: bool(options[OPT_HAUSBILD]),
            **{key: str(options.get(key) or "") for key in HAUS_ENTITAETEN},
            **{key: str(options.get(key) or werte[0]) for key, werte in HAUS_VORZEICHEN.items()},
        }
    eintraege = hass.config_entries.async_entries(ENERGY_HUB_DOMAIN)
    hub = {**eintraege[0].data, **eintraege[0].options} if eintraege else {}
    out: dict[str, Any] = {OPT_HAUSBILD: True}
    for key, vorzeichen in HAUS_ENTITAETEN.items():
        vom_hub = str(hub.get(key) or "")
        gilt_hub = bool(vom_hub) and _bekannt(hass, vom_hub)
        out[key] = (
            vom_hub
            if gilt_hub
            else next((eid for eid in HAUS_VORSCHLAG[key] if _bekannt(hass, eid)), "")
        )
        if vorzeichen:
            erlaubt = HAUS_VORZEICHEN[vorzeichen]
            wert = hub.get(vorzeichen) if gilt_hub else None
            out[vorzeichen] = wert if wert in erlaubt else erlaubt[0]
    return out


def fuer_panel(hass: HomeAssistant, options: Mapping[str, Any]) -> dict[str, Any]:
    """Was das Panel braucht; nur belegte Entitäten, Vorzeichen als +1 oder −1.

    ``netz`` zählt Bezug positiv, ``akku`` Entladen positiv.
    """
    felder = auswahl(hass, options)
    netz, akku, soc, wallbox = (felder[key] for key in HAUS_ENTITAETEN)
    entitaeten = {"netz": netz, "akku": akku, "soc": soc, "wallbox": wallbox}
    return {
        "an": felder[OPT_HAUSBILD],
        "entitaeten": {key: eid for key, eid in entitaeten.items() if eid},
        "vorzeichen": {
            name: 1 if felder[key] == HAUS_VORZEICHEN[key][0] else -1
            for name, key in zip(("netz", "akku"), HAUS_VORZEICHEN, strict=True)
        },
    }
