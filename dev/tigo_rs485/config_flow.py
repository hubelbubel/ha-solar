"""Einrichtung der Attrappe ohne Eingaben."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult


class TigoConfigFlow(ConfigFlow, domain="tigo_rs485"):
    """Legt sofort den Eintrag an."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_create_entry(title="Tigo Attrappe", data={})
