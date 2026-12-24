"""Zweite Dachfläche (Nordseite): Auswahl in den Optionen und Wirkung auf die Entitäten."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import add_tigo


async def test_optionen_nordseite(
    hass: HomeAssistant, entry: MockConfigEntry, azzurro: None, hass_ws_client: Any
) -> None:
    add_tigo(hass, {"A1": 240.0, "A2": 250.0, "A14": 80.0, "A15": 82.0})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.data.lage.weak == ["A14", "A15"]

    flow = hass.config_entries.options
    result = await flow.async_init(entry.entry_id)
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "flaeche"})
    result = await flow.async_configure(
        result["flow_id"], {"zweite_flaeche_paneele": ["A14", "A15"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.runtime_data.data.lage.weak == []

    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "solar/config"})
    assert (await ws.receive_json())["result"]["flaeche"] == {
        "name": "Nordseite",
        "paneele": ["A14", "A15"],
    }


async def test_ohne_optimierer_abbruch(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    flow = hass.config_entries.options
    result = await flow.async_init(loaded.entry_id)
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "flaeche"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "keine_paneele"
