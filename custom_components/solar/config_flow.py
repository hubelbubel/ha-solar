"""Einrichtung: Wechselrichter per Modbus (oder Sensoren wählen), Netzzähler, Tigo-Strings.

Schritt 1 fragt nach der Adresse des Wechselrichters (ZCS Azzurro HYD, Modbus TCP). Leer
lassen heißt: Solar liest Sensoren, die es schon gibt; Schritt 2 fragt dann nach ihnen.
Ist der Energy Hub eingerichtet, übernimmt das Formular dessen Auswahl; sonst schlägt es die
Namen einer Modbus-Konfiguration für ZCS Azzurro vor, soweit es die Entitäten gibt.
Die Optionen nehmen Strompreise und Anschaffungskosten für die Ersparnis auf.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
import logging
from typing import Any

from homeassistant.components.modbus import async_get_temporary_unit
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    BooleanSelector,
    DateSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
)
from homeassistant.util import dt as dt_util
from modbus_connection import ModbusError, ModbusTcpParams
import probatio

from .const import (
    CONF_HOST,
    CONF_PORT,
    CONF_UNIT_ID,
    DEFAULT_PORT,
    DEFAULT_UNIT_ID,
    DOMAIN,
    ENERGY_HUB_DOMAIN,
    ENT_GRID_EXPORT,
    ENT_GRID_IMPORT,
    ENT_PV_ENERGY_TOTAL,
    ENTITY_KEYS,
    FLAECHE_NAME,
    GRID_KEYS,
    GRID_SUGGESTIONS,
    HAUS_ENTITAETEN,
    HAUS_VORZEICHEN,
    INVERTER_FIELDS,
    MAX_PRO_STUNDE,
    OPT_FLAECHE_NAME,
    OPT_FLAECHE_PANEELE,
    OPT_HAUSBILD,
    OPT_KOSTEN,
    OPT_KWP,
    OPT_PREISE,
    OPT_STARTWERT,
    SETTING_KEYS,
    SUGGESTIONS,
    TIGO_DOMAIN,
    ZUSATZ_KEYS,
    ZUSATZ_VORSCHLAG,
)
from .geraet.azzurro import STATUS_ADDRESS
from .geraet.bilanz import Ausreisser, parse_preise
from .hausbild import auswahl
from .statistik import (
    DatenbankBeschaeftigt,
    async_anhaengen,
    async_ausreisser,
    async_kandidaten,
    async_reparieren,
)

_LOGGER = logging.getLogger(__name__)

TITLE = "Azzurro Solar"


def suggestions(hass: HomeAssistant) -> dict[str, str]:
    """Vorbelegung: Auswahl des Energy Hub, sonst vorhandene Azzurro-Entitäten."""
    grid = {
        key: eid
        for key, ids in GRID_SUGGESTIONS.items()
        if (eid := next((i for i in ids if hass.states.get(i) is not None), None))
    }
    hub = hass.config_entries.async_entries(ENERGY_HUB_DOMAIN)
    if hub:
        conf = {**hub[0].data, **hub[0].options}
        taken = {
            key: str(conf[key])
            for key in (*ENTITY_KEYS, *SETTING_KEYS)
            if conf.get(key) and (key in SETTING_KEYS or hass.states.get(str(conf[key])))
        }
        if any(key in taken for key in ENTITY_KEYS):
            return {**taken, **grid}
    return {
        **{key: eid for key, eid in SUGGESTIONS.items() if hass.states.get(eid) is not None},
        **grid,
    }


def _vorschlag(hass: HomeAssistant, worte: tuple[tuple[str, ...], ...]) -> str | None:
    """Erster Zähler, dessen ID alle Wörter einer Gruppe enthält.

    Nur mit ``state_class`` für Zähler: Ohne sie führt Home Assistant keine Statistik,
    und Ertrag und Ersparnis hätten nichts zu rechnen.
    """
    ids = sorted(
        st.entity_id
        for st in hass.states.async_all("sensor")
        if st.attributes.get("unit_of_measurement") in ("kWh", "Wh", "MWh")
        and st.attributes.get("state_class") in ("total", "total_increasing")
    )
    for gruppe in worte:
        for entity_id in ids:
            if all(w in entity_id for w in gruppe):
                return entity_id
    return None


def _kwh(value: float) -> str:
    """kWh deutsch mit Tausenderpunkt und einer Nachkommastelle."""
    return f"{value:,.1f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _optional(key: str, default: Any) -> probatio.Optional:
    return probatio.Optional(
        key, description={"suggested_value": default} if default not in (None, "") else None
    )


def _number(minimum: int, maximum: int) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(min=minimum, max=maximum, step=1, mode=NumberSelectorMode.BOX)
    )


def _modbus_schema(defaults: Mapping[str, Any]) -> probatio.Schema:
    return probatio.Schema(
        {
            _optional(CONF_HOST, defaults.get(CONF_HOST)): TextSelector(),
            probatio.Required(
                CONF_PORT, default=int(defaults.get(CONF_PORT, DEFAULT_PORT))
            ): _number(1, 65535),
            probatio.Required(
                CONF_UNIT_ID, default=int(defaults.get(CONF_UNIT_ID, DEFAULT_UNIT_ID))
            ): _number(1, 247),
        }
    )


def _sources_schema(defaults: Mapping[str, Any], modbus: bool) -> probatio.Schema:
    fields: dict[Any, Any] = {}
    # Ohne Filter nach Geräteklasse: Sensoren aus einer Modbus-YAML haben oft keine.
    config = EntitySelectorConfig(domain="sensor")
    if not modbus:
        for key, _device_class in INVERTER_FIELDS:
            fields[_optional(key, defaults.get(key))] = EntitySelector(config)
    for key in GRID_KEYS:
        fields[_optional(key, defaults.get(key))] = EntitySelector(config)
    for key in SETTING_KEYS:
        fields[_optional(key, defaults.get(key))] = TextSelector()
    return probatio.Schema(fields)


def _clean(user_input: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in user_input.items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = int(value)
        elif value and str(value).strip():
            out[key] = str(value).strip()
    return out


async def async_probe(hass: HomeAssistant, data: Mapping[str, Any]) -> str | None:
    """Liest den Status des Wechselrichters; Rückgabe: Fehlerschlüssel oder None."""
    params = ModbusTcpParams(host=str(data[CONF_HOST]), port=int(data[CONF_PORT]))
    try:
        async with async_get_temporary_unit(hass, params, int(data[CONF_UNIT_ID])) as unit:
            await unit.read_holding_registers(STATUS_ADDRESS, 1)
    except HomeAssistantError:
        return "in_use"
    except (ModbusError, OSError, TimeoutError) as err:
        _LOGGER.debug("Wechselrichter nicht erreichbar: %s", err)
        return "cannot_connect"
    return None


def _check(hass: HomeAssistant, data: Mapping[str, Any]) -> str | None:
    """Fehlerschlüssel oder None. Es braucht Modbus, einen Sensor oder tigo_rs485."""
    if data.get(CONF_HOST) or any(key in data for key in ENTITY_KEYS):
        return None
    if hass.config_entries.async_entries(TIGO_DOMAIN):
        return None
    return "nothing_selected"


class SolarConfigFlow(ConfigFlow, domain=DOMAIN):
    """Richtet die PV-Anlage ein; es gibt nur einen Eintrag."""

    VERSION = 1
    MINOR_VERSION = 2

    def __init__(self) -> None:
        self._modbus: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SolarOptionsFlow:
        return SolarOptionsFlow()

    async def _modbus_step(
        self, step_id: str, next_step: str, user_input: dict[str, Any] | None, defaults: Any
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            if not data.get(CONF_HOST) or not (error := await async_probe(self.hass, data)):
                self._modbus = data if data.get(CONF_HOST) else {}
                step = (
                    self.async_step_quellen
                    if next_step == "quellen"
                    else self.async_step_reconfigure_quellen
                )
                return await step()
            errors["base"] = error
            defaults = data
        return self.async_show_form(
            step_id=step_id, data_schema=_modbus_schema(defaults), errors=errors
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return await self._modbus_step("user", "quellen", user_input, {})

    async def async_step_quellen(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        modbus = bool(self._modbus)
        if user_input is not None:
            data = {**self._modbus, **_clean(user_input)}
            if error := _check(self.hass, data):
                errors["base"] = error
            else:
                return self.async_create_entry(title=TITLE, data=data)
        defaults = _clean(user_input) if user_input is not None else suggestions(self.hass)
        return self.async_show_form(
            step_id="quellen", data_schema=_sources_schema(defaults, modbus), errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        return await self._modbus_step(
            "reconfigure", "reconfigure_quellen", user_input, dict(entry.data)
        )

    async def async_step_reconfigure_quellen(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        modbus = bool(self._modbus)
        if user_input is not None:
            data = {**self._modbus, **_clean(user_input)}
            if modbus:
                # Felder des Wechselrichters setzt Solar selbst (eigene Entitäten)
                data.update({k: v for k, v in entry.data.items() if k in ENTITY_KEYS})
            if error := _check(self.hass, data):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(entry, data=data)
        defaults = _clean(user_input) if user_input is not None else dict(entry.data)
        if not any(defaults.get(key) for key in GRID_KEYS):
            defaults.update({k: v for k, v in suggestions(self.hass).items() if k in GRID_KEYS})
        return self.async_show_form(
            step_id="reconfigure_quellen",
            data_schema=_sources_schema(defaults, modbus),
            errors=errors,
        )


class SolarOptionsFlow(OptionsFlowWithReload):
    """Strompreise und Anschaffungskosten; Zählerstatistik anhängen und reparieren."""

    _statistik: str = ""
    _fehler: list[Ausreisser]
    _max: float = MAX_PRO_STUNDE

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=["ersparnis", "anlage", "hausbild", "flaeche", "anhaengen", "reparieren"],
        )

    def _ziele(self) -> list[str]:
        """Ziele fürs Anhängen einer älteren Statistik, auch Netz, Akku und Wallbox."""
        registry = er.async_get(self.hass)
        own = sorted(
            ent.entity_id
            for ent in er.async_entries_for_config_entry(registry, self.config_entry.entry_id)
            if ent.domain == "sensor" and ent.entity_id.endswith("_gesamt")
            and not ent.entity_id.startswith("sensor.solar_ersparnis")
        )  # fmt: skip
        conf = {**self.config_entry.data, **self.config_entry.options}
        keys = (ENT_PV_ENERGY_TOTAL, ENT_GRID_IMPORT, ENT_GRID_EXPORT, *ZUSATZ_KEYS)
        extra = [str(conf[k]) for k in keys if conf.get(k)]
        return list(dict.fromkeys([*own, *extra]))

    async def async_step_anhaengen(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        ziele = self._ziele()
        if not ziele:
            return self.async_abort(reason="kein_ziel")
        if user_input is not None:
            quelle, ziel = str(user_input["quelle"]), str(user_input["ziel"])
            if quelle == ziel:
                errors["quelle"] = "gleich"
            else:
                ab = None
                if user_input.get("ab"):
                    tag = date.fromisoformat(str(user_input["ab"]))
                    ab = datetime(
                        tag.year, tag.month, tag.day, tzinfo=dt_util.get_default_time_zone()
                    )
                anzahl = 0
                try:
                    anzahl = await async_anhaengen(self.hass, quelle, ziel, ab)
                    if not anzahl:
                        errors["base"] = "nichts_davor"
                except DatenbankBeschaeftigt:
                    errors["base"] = "beschaeftigt"
                if anzahl:
                    return self.async_abort(
                        reason="angehaengt",
                        description_placeholders={
                            "anzahl": str(anzahl),
                            "quelle": quelle,
                            "ziel": ziel,
                        },
                    )
        default_ziel = next((z for z in ziele if z.endswith("erzeugung_gesamt")), ziele[0])
        quellen = await async_kandidaten(self.hass, "")
        schema = probatio.Schema(
            {
                probatio.Required("quelle"): SelectSelector(
                    SelectSelectorConfig(options=quellen, mode=SelectSelectorMode.DROPDOWN)
                ),
                probatio.Required("ziel", default=default_ziel): SelectSelector(
                    SelectSelectorConfig(options=ziele, mode=SelectSelectorMode.DROPDOWN)
                ),
                probatio.Optional("ab"): DateSelector(),
            }
        )
        return self.async_show_form(step_id="anhaengen", data_schema=schema, errors=errors)

    async def async_step_reparieren(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        quellen = await async_kandidaten(self.hass, "")
        if not quellen:
            return self.async_abort(reason="kein_ziel")
        if user_input is not None:
            self._statistik = str(user_input["statistik"])
            self._max = float(user_input["max_pro_stunde"])
            try:
                self._fehler = await async_ausreisser(self.hass, self._statistik, self._max)
            except DatenbankBeschaeftigt:
                errors["base"] = "beschaeftigt"
            else:
                if self._fehler:
                    return await self.async_step_reparieren_ok()
                errors["base"] = "keine_ausreisser"
        default = next((q for q in quellen if q.endswith("erzeugung_gesamt")), quellen[0])
        schema = probatio.Schema(
            {
                probatio.Required("statistik", default=default): SelectSelector(
                    SelectSelectorConfig(options=quellen, mode=SelectSelectorMode.DROPDOWN)
                ),
                probatio.Required("max_pro_stunde", default=MAX_PRO_STUNDE): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=1000, step=1, unit_of_measurement="kWh",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
            }
        )  # fmt: skip
        return self.async_show_form(step_id="reparieren", data_schema=schema, errors=errors)

    async def async_step_reparieren_ok(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        anzahl = str(len(self._fehler))
        if user_input is not None:
            try:
                anzahl = str(await async_reparieren(self.hass, self._statistik, self._max))
            except DatenbankBeschaeftigt:
                return self.async_abort(reason="beschaeftigt")
            return self.async_abort(
                reason="repariert",
                description_placeholders={"anzahl": anzahl, "statistik": self._statistik},
            )
        zuviel = sum(f.zuwachs - f.korrigiert for f in self._fehler)
        tz = dt_util.get_default_time_zone()
        beispiele = "\n".join(
            f"- {datetime.fromtimestamp(f.start, tz):%d.%m.%Y %H:00}: "
            f"{_kwh(f.zuwachs)} → {_kwh(f.korrigiert)} kWh"
            for f in sorted(self._fehler, key=lambda f: -abs(f.korrektur))[:8]
        )
        return self.async_show_form(
            step_id="reparieren_ok",
            data_schema=probatio.Schema({}),
            description_placeholders={
                "anzahl": anzahl,
                "statistik": self._statistik,
                "zuviel": _kwh(zuviel),
                "beispiele": beispiele,
            },
        )

    async def async_step_anlage(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            daten = {**self.config_entry.options, OPT_KWP: float(user_input.get(OPT_KWP) or 0)}
            for key in ZUSATZ_KEYS:
                daten[key] = user_input.get(key) or ""
            return self.async_create_entry(data=daten)
        current = self.config_entry.options
        energie = EntitySelector(EntitySelectorConfig(domain="sensor", device_class="energy"))
        fields: dict[Any, Any] = {
            probatio.Optional(OPT_KWP, default=current.get(OPT_KWP, 0)): NumberSelector(
                NumberSelectorConfig(
                    min=0, max=1000, step=0.01, unit_of_measurement="kWp",
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }  # fmt: skip
        for key, worte in ZUSATZ_VORSCHLAG.items():
            vorschlag = current.get(key) if key in current else _vorschlag(self.hass, worte)
            fields[_optional(key, vorschlag)] = energie
        return self.async_show_form(step_id="anlage", data_schema=probatio.Schema(fields))

    async def async_step_flaeche(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Paneele einer zweiten Dachfläche, die nur untereinander verglichen werden."""
        current = self.config_entry.options
        gewaehlt = [str(label) for label in current.get(OPT_FLAECHE_PANEELE) or []]
        # ohne laufende Integration (Einrichtung gescheitert) gibt es keinen Coordinator
        coordinator = getattr(self.config_entry, "runtime_data", None)
        vorhanden = [p["label"] for p in coordinator.layout()["panels"]] if coordinator else []
        # schon Gewähltes bleibt wählbar, auch wenn der Optimierer gerade fehlt
        labels = list(dict.fromkeys([*vorhanden, *gewaehlt]))
        if not labels:
            return self.async_abort(reason="keine_paneele")
        if user_input is not None:
            return self.async_create_entry(
                data={
                    **current,
                    OPT_FLAECHE_PANEELE: user_input.get(OPT_FLAECHE_PANEELE) or [],
                    OPT_FLAECHE_NAME: str(user_input.get(OPT_FLAECHE_NAME) or "").strip(),
                }
            )
        schema = probatio.Schema(
            {
                _optional(OPT_FLAECHE_PANEELE, gewaehlt): SelectSelector(
                    SelectSelectorConfig(
                        options=labels, multiple=True, mode=SelectSelectorMode.DROPDOWN
                    )
                ),
                _optional(OPT_FLAECHE_NAME, current.get(OPT_FLAECHE_NAME) or FLAECHE_NAME): (
                    TextSelector()
                ),
            }
        )
        return self.async_show_form(step_id="flaeche", data_schema=schema)

    async def async_step_hausbild(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            daten = {**self.config_entry.options, OPT_HAUSBILD: bool(user_input[OPT_HAUSBILD])}
            for key in (*HAUS_ENTITAETEN, *HAUS_VORZEICHEN):
                daten[key] = user_input.get(key) or ""
            return self.async_create_entry(data=daten)
        felder = auswahl(self.hass, self.config_entry.options)
        sensor = EntitySelector(EntitySelectorConfig(domain="sensor"))
        fields: dict[Any, Any] = {
            probatio.Required(OPT_HAUSBILD, default=felder[OPT_HAUSBILD]): BooleanSelector()
        }
        for key, vorzeichen in HAUS_ENTITAETEN.items():
            fields[_optional(key, felder[key])] = sensor
            if vorzeichen:
                fields[probatio.Required(vorzeichen, default=felder[vorzeichen])] = SelectSelector(
                    SelectSelectorConfig(
                        options=list(HAUS_VORZEICHEN[vorzeichen]), translation_key=vorzeichen
                    )
                )
        return self.async_show_form(step_id="hausbild", data_schema=probatio.Schema(fields))

    async def async_step_ersparnis(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"zeile": ""}
        if user_input is not None:
            text = str(user_input.get(OPT_PREISE) or "")
            try:
                parse_preise(text)
            except ValueError as err:
                line = int(err.args[0]) if err.args else 0
                errors[OPT_PREISE] = "preis_doppelt" if line == 0 else "preis_zeile"
                placeholders["zeile"] = str(line)
            else:
                return self.async_create_entry(
                    data={
                        **self.config_entry.options,
                        OPT_KOSTEN: float(user_input.get(OPT_KOSTEN) or 0),
                        OPT_STARTWERT: float(user_input.get(OPT_STARTWERT) or 0),
                        OPT_PREISE: text.strip(),
                    }
                )
        current = user_input or self.config_entry.options
        money = NumberSelector(
            NumberSelectorConfig(
                min=0, max=1_000_000, step=0.01, mode=NumberSelectorMode.BOX,
                unit_of_measurement="€",
            )
        )  # fmt: skip
        schema = probatio.Schema(
            {
                probatio.Optional(OPT_KOSTEN, default=current.get(OPT_KOSTEN, 0)): money,
                probatio.Optional(OPT_STARTWERT, default=current.get(OPT_STARTWERT, 0)): money,
                _optional(OPT_PREISE, current.get(OPT_PREISE)): TextSelector(
                    TextSelectorConfig(multiline=True)
                ),
            }
        )
        return self.async_show_form(
            step_id="ersparnis",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )
