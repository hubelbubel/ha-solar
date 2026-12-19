"""Umzug von der Modbus-YAML und den Verbrauchszähler-Helfern auf die Entitäten von Solar.

Home Assistant führt Verlauf und Langzeitstatistik unter der Entitäts-ID. Benennt man eine
Entität im Entitätsregister um, schreibt der Recorder beides auf die neue ID um, solange es
die neue ID dort noch nicht gibt. Deshalb legt Solar die betroffenen Entitäten erst nach dem
Umzug an:

1. Die alte Entität (verwaist, weil die YAML entfernt ist, oder ein Helfer) wird auf die
   neue ID umbenannt; der Recorder zieht Verlauf und Statistik mit.
2. Der alte Eintrag (bzw. der Helfer) wird entfernt.
3. Solar lädt neu und legt seine Entität unter der nun freien ID an.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from .const import CONF_HOST, DOMAIN, ISSUE_UMZUG, ISSUE_YAML, LEGACY_HELPERS
from .geraet.azzurro import REGISTERS

_LOGGER = logging.getLogger(__name__)

_BY_LEGACY = {reg.legacy: reg for reg in REGISTERS if reg.legacy}


@dataclass(frozen=True)
class Altlast:
    """Eine Entität aus der YAML oder ein Helfer, den Solar ersetzt."""

    entity_id: str
    unique_id: str | None
    """unique_id der Solar-Entität, die übernimmt; None: entfällt ersatzlos."""
    target: str | None
    """Neue Entitäts-ID; None: entfällt ersatzlos."""
    helper_entry_id: str | None = None
    live: bool = False
    """Die Modbus-YAML liefert noch Werte (nicht nur einen wiederhergestellten Zustand)."""


@callback
def altlasten(hass: HomeAssistant, entry: ConfigEntry) -> list[Altlast]:
    """Was in diesem Home Assistant noch umzuziehen ist."""
    registry = er.async_get(hass)
    entry_id = entry.entry_id
    out: list[Altlast] = []
    if entry.data.get(CONF_HOST):
        for ent in registry.entities.values():
            if ent.platform != "modbus" or ent.domain != "sensor":
                continue
            reg = _BY_LEGACY.get(str(ent.unique_id))
            if reg is None:
                continue
            state = hass.states.get(ent.entity_id)
            live = state is not None and not state.attributes.get("restored")
            out.append(
                Altlast(ent.entity_id, f"{entry_id}_azzurro_{reg.key}", reg.entity_id, None, live)
            )
    for old_id, key in LEGACY_HELPERS.items():
        helper = registry.async_get(old_id)
        if helper is None or helper.platform != "utility_meter":
            continue
        out.append(
            Altlast(
                old_id,
                f"{entry_id}_{key}" if key else None,
                f"sensor.solar_{key}" if key else None,
                helper.config_entry_id,
            )
        )
    return sorted(out, key=lambda a: a.entity_id)


@callback
def pending_unique_ids(hass: HomeAssistant, entry: ConfigEntry) -> set[str]:
    """Solar-Entitäten, die erst nach dem Umzug angelegt werden.

    Gibt es die Solar-Entität schon, wartet sie nicht (dann bleibt der alte Verlauf unter
    der alten ID).
    """
    registry = er.async_get(hass)
    return {
        a.unique_id
        for a in altlasten(hass, entry)
        if a.unique_id and registry.async_get_entity_id("sensor", DOMAIN, a.unique_id) is None
    }


@callback
def async_check_issues(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reparaturhinweise: erst die YAML entfernen, dann den Umzug bestätigen."""
    alt = altlasten(hass, entry)
    live = [a for a in alt if a.live]
    if live:
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_YAML,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_YAML,
            translation_placeholders={"count": str(len(live))},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_YAML)
    if alt and not live:
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_UMZUG,
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_UMZUG,
            translation_placeholders={"count": str(len(alt))},
            data={"entry_id": entry.entry_id},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_UMZUG)


def liste(alt: list[Altlast]) -> str:
    """Zeilen „alt → neu“ für den Reparaturhinweis."""
    lines = []
    for a in alt:
        if a.target is None:
            lines.append(f"- `{a.entity_id}` → entfällt")
        elif a.target == a.entity_id:
            lines.append(f"- `{a.entity_id}` (bleibt)")
        else:
            lines.append(f"- `{a.entity_id}` → `{a.target}`")
    return "\n".join(lines)


async def async_migrate(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, str | None]:
    """Zieht Verlauf und Statistik um, entfernt die alten Einträge und lädt Solar neu.

    Rückgabe: alte ID → neue ID (None: entfallen).
    """
    registry = er.async_get(hass)
    result: dict[str, str | None] = {}
    for a in altlasten(hass, entry):
        if a.live:
            continue
        current = a.entity_id
        own = registry.async_get_entity_id("sensor", DOMAIN, a.unique_id) if a.unique_id else None
        if a.target and a.target != current:
            if own is None and registry.async_get(a.target) is None:
                state = hass.states.get(current)
                registry.async_update_entity(current, new_entity_id=a.target)
                if state is not None and state.attributes.get("restored"):
                    # nur der Platzhalter der verwaisten Entität, nicht der Verlauf
                    hass.states.async_remove(current)
                current = a.target
            else:
                _LOGGER.warning(
                    "%s ist schon belegt; der Verlauf von %s bleibt unter der alten ID",
                    a.target,
                    current,
                )
        if a.helper_entry_id and hass.config_entries.async_get_entry(a.helper_entry_id):
            await hass.config_entries.async_remove(a.helper_entry_id)
        if registry.async_get(current) is not None:
            registry.async_remove(current)
        result[a.entity_id] = a.target
    ir.async_delete_issue(hass, DOMAIN, ISSUE_UMZUG)
    hass.config_entries.async_schedule_reload(entry.entry_id)
    return result
