"""Reparaturhinweis „Verlauf übernehmen“: alte Entitäten auf die von Solar umziehen."""

from __future__ import annotations

from typing import Any

from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import HomeAssistant
import probatio

from .const import ISSUE_UMZUG
from .migration import altlasten, async_migrate, liste


class UmzugFlow(RepairsFlow):
    """Zeigt, was umzieht, und zieht nach Bestätigung um."""

    def __init__(self, entry_id: str) -> None:
        self.entry_id = entry_id

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> RepairsFlowResult:
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        entry = self.hass.config_entries.async_get_entry(self.entry_id)
        if entry is None:
            return self.async_abort(reason="not_loaded")
        alt = altlasten(self.hass, entry)
        if any(a.live for a in alt):
            return self.async_abort(reason="yaml_aktiv")
        if user_input is not None:
            result = await async_migrate(self.hass, entry)
            return self.async_create_entry(data={"umgezogen": len(result)})
        return self.async_show_form(
            step_id="confirm",
            data_schema=probatio.Schema({}),
            description_placeholders={"liste": liste(alt)},
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    assert issue_id == ISSUE_UMZUG and data is not None
    return UmzugFlow(str(data["entry_id"]))
