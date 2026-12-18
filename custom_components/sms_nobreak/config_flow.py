"""Config flow for the Nobreak (serial UPS) integration.

Step 1 asks which brand/model of UPS the user has (the model decides the
protocol and the default parameters, so nobody has to know what "Megatec"
means). Step 2 lists the serial/USB devices detected on the host, with a
manual-entry fallback, and shows every parameter pre-filled from the model
so it can still be adjusted.
"""
from __future__ import annotations

import glob
import logging
import os
from typing import Any

import serial
import serial.tools.list_ports
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_BATTERY_HIGH,
    CONF_BATTERY_LOW,
    CONF_BAUDRATE,
    CONF_CAPACITY_VA,
    CONF_MODEL,
    CONF_POWER_FACTOR,
    CONF_SCAN_INTERVAL,
    CONF_SERIAL_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MANUAL_ENTRY_VALUE,
)
from .models import MODELS, UpsModel, get_model
from .protocols import ProtocolError, UpsProtocol, create_protocol

_LOGGER = logging.getLogger(__name__)


def _by_id_for(device_path: str) -> str | None:
    """Return the stable /dev/serial/by-id/... path for a device, if one exists.

    Using the by-id symlink means the configured port keeps working even if
    the USB device enumerates as a different /dev/ttyUSBx or /dev/ttyACMx
    after a reboot or a hub replug.
    """
    for link in glob.glob("/dev/serial/by-id/*"):
        try:
            if os.path.realpath(link) == os.path.realpath(device_path):
                return link
        except OSError:
            continue
    return None


def _discover_ports() -> dict[str, str]:
    """Return {value: label} for every serial port currently detected."""
    ports: dict[str, str] = {}
    for info in serial.tools.list_ports.comports():
        stable_path = _by_id_for(info.device)
        value = stable_path or info.device
        label_bits = [info.device]
        if info.manufacturer:
            label_bits.append(info.manufacturer)
        if info.description and info.description not in ("n/a", info.device):
            label_bits.append(info.description)
        ports[value] = " – ".join(label_bits)
    return ports


def _protocol_for(model: UpsModel, user_input: dict[str, Any]) -> UpsProtocol:
    return create_protocol(
        model.protocol,
        battery_low=user_input.get(CONF_BATTERY_LOW, model.battery_voltage_low),
        battery_high=user_input.get(CONF_BATTERY_HIGH, model.battery_voltage_high),
    )


def _test_connection(port: str, baudrate: int, protocol: UpsProtocol) -> bool:
    """Open the port and confirm a valid status reply comes back."""
    with serial.Serial(port, baudrate, timeout=3) as conn:
        conn.reset_input_buffer()
        conn.write(protocol.frame_status())
        raw = protocol.read_response(conn)
    try:
        protocol.parse_status(raw)
    except ProtocolError:
        return False
    return True


def _model_schema() -> vol.Schema:
    options = [
        SelectOptionDict(value=model.key, label=f"{model.brand} · {model.name}")
        for model in MODELS.values()
    ]
    return vol.Schema(
        {
            vol.Required(CONF_MODEL): SelectSelector(
                SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
            )
        }
    )


def _tuning_fields(model: UpsModel, current: dict[str, Any] | None = None) -> dict[Any, Any]:
    """Parameters shared by the setup form and the options form."""
    current = current or {}
    fields: dict[Any, Any] = {
        vol.Required(
            CONF_CAPACITY_VA, default=current.get(CONF_CAPACITY_VA, model.capacity_va)
        ): int,
        vol.Required(
            CONF_POWER_FACTOR, default=current.get(CONF_POWER_FACTOR, model.power_factor)
        ): vol.Coerce(float),
        vol.Required(
            CONF_SCAN_INTERVAL, default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        ): int,
    }
    if model.uses_battery_voltage_window:
        fields[
            vol.Required(
                CONF_BATTERY_LOW,
                default=current.get(CONF_BATTERY_LOW, model.battery_voltage_low),
            )
        ] = vol.Coerce(float)
        fields[
            vol.Required(
                CONF_BATTERY_HIGH,
                default=current.get(CONF_BATTERY_HIGH, model.battery_voltage_high),
            )
        ] = vol.Coerce(float)
    return fields


def _port_schema(model: UpsModel, discovered: dict[str, str] | None = None) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if discovered is not None:
        options = [SelectOptionDict(value=v, label=label) for v, label in discovered.items()]
        options.append(
            SelectOptionDict(value=MANUAL_ENTRY_VALUE, label="Digitar caminho manualmente…")
        )
        fields[vol.Required(CONF_SERIAL_PORT)] = SelectSelector(
            SelectSelectorConfig(options=options, mode=SelectSelectorMode.DROPDOWN)
        )
    else:
        fields[vol.Required(CONF_SERIAL_PORT)] = str
    fields[vol.Required(CONF_BAUDRATE, default=model.baudrate)] = int
    fields.update(_tuning_fields(model))
    return vol.Schema(fields)


def _battery_window_valid(model: UpsModel, values: dict[str, Any]) -> bool:
    if not model.uses_battery_voltage_window:
        return True
    return values[CONF_BATTERY_LOW] < values[CONF_BATTERY_HIGH]


class SmsNobreakConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for the Nobreak integration."""

    VERSION = 1

    def __init__(self) -> None:
        self._model: UpsModel | None = None
        self._discovered_ports: dict[str, str] = {}

    async def _validate_and_create(
        self, user_input: dict[str, Any]
    ) -> tuple[FlowResult | None, str | None]:
        """Validate the connection and create the entry.

        Returns ``(result, None)`` on success or ``(None, error_key)`` so the
        caller can show the form again with the error.
        """
        model = self._model
        assert model is not None
        port = user_input[CONF_SERIAL_PORT]
        baudrate = user_input[CONF_BAUDRATE]

        if not _battery_window_valid(model, user_input):
            return None, "invalid_battery_window"

        protocol = _protocol_for(model, user_input)
        try:
            ok = await self.hass.async_add_executor_job(
                _test_connection, port, baudrate, protocol
            )
        except serial.SerialException:
            return None, "cannot_connect"
        if not ok:
            return None, "invalid_response"

        await self.async_set_unique_id(port)
        self._abort_if_unique_id_configured()

        options = {
            key: user_input[key]
            for key in (
                CONF_CAPACITY_VA,
                CONF_POWER_FACTOR,
                CONF_SCAN_INTERVAL,
                CONF_BATTERY_LOW,
                CONF_BATTERY_HIGH,
            )
            if key in user_input
        }
        return (
            self.async_create_entry(
                title=model.title,
                data={
                    CONF_SERIAL_PORT: port,
                    CONF_BAUDRATE: baudrate,
                    CONF_MODEL: model.key,
                },
                options=options,
            ),
            None,
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Step 1: which UPS is it?"""
        if user_input is not None:
            self._model = get_model(user_input[CONF_MODEL])
            return await self.async_step_port()
        return self.async_show_form(step_id="user", data_schema=_model_schema())

    async def async_step_port(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Step 2: pick the detected serial device and review the parameters."""
        assert self._model is not None
        errors: dict[str, str] = {}

        if not self._discovered_ports:
            self._discovered_ports = await self.hass.async_add_executor_job(_discover_ports)

        if user_input is not None:
            if user_input[CONF_SERIAL_PORT] == MANUAL_ENTRY_VALUE:
                return await self.async_step_manual_port()
            result, error = await self._validate_and_create(user_input)
            if result is not None:
                return result
            errors["base"] = error  # type: ignore[assignment]

        return self.async_show_form(
            step_id="port",
            data_schema=_port_schema(self._model, self._discovered_ports),
            errors=errors,
            description_placeholders={
                "model": self._model.title,
                "count": str(len(self._discovered_ports)),
            },
        )

    async def async_step_manual_port(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        assert self._model is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            result, error = await self._validate_and_create(user_input)
            if result is not None:
                return result
            errors["base"] = error  # type: ignore[assignment]

        return self.async_show_form(
            step_id="manual_port",
            data_schema=_port_schema(self._model, None),
            errors=errors,
            description_placeholders={"model": self._model.title},
        )

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> "SmsNobreakOptionsFlow":
        return SmsNobreakOptionsFlow()


class SmsNobreakOptionsFlow(config_entries.OptionsFlow):
    """Lets the user tweak capacity, power factor, poll interval and the
    battery voltage window after setup.

    ``self.config_entry`` is provided by the base class; assigning it
    manually is no longer supported by current Home Assistant releases.
    """

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        model = get_model(self.config_entry.data.get(CONF_MODEL))
        errors: dict[str, str] = {}

        if user_input is not None:
            if _battery_window_valid(model, user_input):
                return self.async_create_entry(title="", data=user_input)
            errors["base"] = "invalid_battery_window"

        schema = vol.Schema(_tuning_fields(model, dict(self.config_entry.options)))
        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            errors=errors,
            description_placeholders={"model": model.title},
        )
