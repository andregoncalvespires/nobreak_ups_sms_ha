"""Config flow, setup, entities and buttons, against Home Assistant itself."""
from __future__ import annotations

from unittest.mock import patch

import pytest
import serial
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sms_nobreak.const import DOMAIN

from .conftest import make_serial

PORT_INPUT = {
    "serial_port": "/dev/ttyACM0",
    "baudrate": 2400,
    "capacity_va": 1800,
    "power_factor": 0.7,
    "scan_interval": 5,
}
TSSHARA_INPUT = {**PORT_INPUT, "battery_voltage_low": 20.8, "battery_voltage_high": 26.0}
SMS_INPUT = {**PORT_INPUT, "capacity_va": 700}


def _keys(hass: HomeAssistant, entry) -> set[str]:
    """Entity keys (unique id without the entry id prefix) of an entry."""
    return {
        e.unique_id.removeprefix(f"{entry.entry_id}_")
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }


def _entity_id(hass: HomeAssistant, entry, key: str) -> str:
    return er.async_get(hass).async_get_entity_id(
        "button" if key.startswith(("start_", "stop_")) else "sensor",
        DOMAIN,
        f"{entry.entry_id}_{key}",
    )


async def _run_flow(hass: HomeAssistant, model: str, port_input: dict):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"model": model})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "port"
    return await hass.config_entries.flow.async_configure(result["flow_id"], port_input)


async def test_tsshara_flow_creates_entry_and_megatec_entities(hass, q1_serial):
    result = await _run_flow(hass, "tsshara_xpro_1800va", TSSHARA_INPUT)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "TS Shara XPro Senoidal 1800VA"
    assert result["data"] == {
        "serial_port": "/dev/ttyACM0",
        "baudrate": 2400,
        "model": "tsshara_xpro_1800va",
    }
    assert result["options"]["battery_voltage_low"] == 20.8

    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    keys = _keys(hass, entry)
    # Q1 reports battery voltage and a single bypass/boost flag...
    assert {"battery_voltage", "bypass_or_boost", "battery_level", "input_vac"} <= keys
    # ...but not the separate bypass/boost flags of the SMS protocol.
    assert not {"bypass", "boost"} & keys
    # The TS Shara sends a constant 25.0, so no temperature sensor is created.
    assert "temperature_c" not in keys

    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, entry.entry_id)})
    assert (device.manufacturer, device.model) == ("TS Shara", "XPro Senoidal 1800VA")

    state = hass.states.get(_entity_id(hass, entry, "battery_level"))
    assert float(state.state) == 69.2  # (24.4 - 20.8) / (26.0 - 20.8)
    watts = hass.states.get(_entity_id(hass, entry, "output_power_watts"))
    assert float(watts.state) == round(0.15 * 1800 * 0.7, 2)


async def test_sms_flow_keeps_the_original_entities(hass, sms_serial):
    result = await _run_flow(hass, "sms_pro_700va", SMS_INPUT)
    await hass.async_block_till_done()

    entry = result["result"]
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "battery_voltage_low" not in result["options"]
    keys = _keys(hass, entry)
    assert {"bypass", "boost", "battery_level", "temperature_c"} <= keys
    assert not {"battery_voltage", "bypass_or_boost"} & keys
    assert float(hass.states.get(_entity_id(hass, entry, "battery_level")).state) == 90.0


async def test_entry_created_before_models_loads_as_sms_pro(hass, sms_serial):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Nobreak (/dev/ttyUSB0)",
        unique_id="/dev/ttyUSB0",
        data={"serial_port": "/dev/ttyUSB0", "baudrate": 2400},  # no "model" key
        options={"capacity_va": 700, "power_factor": 0.7, "scan_interval": 5},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert {"bypass", "boost"} <= _keys(hass, entry)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, entry.entry_id)})
    assert device.model == "PRO 700VA"


async def test_wrong_model_for_the_device_is_reported(hass):
    # The port answers with SMS binary data, but the user picked a Megatec model.
    cls = make_serial(q1=b"\x3d\x00\x0d")
    with patch("serial.Serial", cls):
        result = await _run_flow(hass, "tsshara_xpro_1800va", TSSHARA_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_response"}


async def test_port_that_cannot_be_opened_is_reported(hass):
    with patch("serial.Serial", side_effect=serial.SerialException("busy")):
        result = await _run_flow(hass, "tsshara_xpro_1800va", TSSHARA_INPUT)
    assert result["errors"] == {"base": "cannot_connect"}


async def test_inverted_battery_window_is_rejected(hass, q1_serial):
    bad = {**TSSHARA_INPUT, "battery_voltage_low": 26.0, "battery_voltage_high": 20.8}
    result = await _run_flow(hass, "tsshara_xpro_1800va", bad)
    assert result["errors"] == {"base": "invalid_battery_window"}


async def test_manual_port_path(hass, q1_serial):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"model": "megatec_generic"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**TSSHARA_INPUT, "serial_port": "__manual__"}
    )
    assert result["step_id"] == "manual_port"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**TSSHARA_INPUT, "serial_port": "/dev/ttyACM9"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["model"] == "megatec_generic"


async def test_buttons_send_the_protocol_specific_frames(hass, q1_serial):
    result = await _run_flow(hass, "tsshara_xpro_1800va", TSSHARA_INPUT)
    await hass.async_block_till_done()
    entry = result["result"]

    for key, frame in (
        ("start_test_10s", b"T\r"),
        ("start_test_5m", b"T05\r"),
        ("start_test_until_low", b"TL\r"),
        ("stop_test", b"CT\r"),
    ):
        await hass.services.async_call(
            "button", "press", {"entity_id": _entity_id(hass, entry, key)}, blocking=True
        )
        q1_serial.conn.write.assert_any_call(frame)


async def test_sms_5min_button_sends_500_centiminutes(hass, sms_serial):
    result = await _run_flow(hass, "sms_pro_700va", SMS_INPUT)
    await hass.async_block_till_done()
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": _entity_id(hass, result["result"], "start_test_5m")},
        blocking=True,
    )
    sms_serial.conn.write.assert_any_call(bytes.fromhex("5401f40000b70d"))


async def test_options_flow_battery_window_only_for_megatec(hass, q1_serial):
    result = await _run_flow(hass, "tsshara_xpro_1800va", TSSHARA_INPUT)
    await hass.async_block_till_done()
    entry = result["result"]

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["type"] is FlowResultType.FORM
    assert {"battery_voltage_low", "battery_voltage_high"} <= {str(k) for k in flow["data_schema"].schema}

    bad = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {"capacity_va": 1800, "power_factor": 0.6, "scan_interval": 10,
         "battery_voltage_low": 30.0, "battery_voltage_high": 25.0},
    )
    assert bad["errors"] == {"base": "invalid_battery_window"}

    ok = await hass.config_entries.options.async_configure(
        flow["flow_id"],
        {"capacity_va": 1800, "power_factor": 0.6, "scan_interval": 10,
         "battery_voltage_low": 31.2, "battery_voltage_high": 39.0},
    )
    await hass.async_block_till_done()
    assert ok["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["battery_voltage_high"] == 39.0
    assert entry.state is ConfigEntryState.LOADED  # reloaded with the new window
    # 24.4 V on a 31.2-39.0 V window is below "empty" -> clamped to 0 %
    assert float(hass.states.get(_entity_id(hass, entry, "battery_level")).state) == 0.0


async def test_options_flow_for_sms_has_no_battery_window(hass, sms_serial):
    result = await _run_flow(hass, "sms_pro_700va", SMS_INPUT)
    await hass.async_block_till_done()
    flow = await hass.config_entries.options.async_init(result["result"].entry_id)
    assert "battery_voltage_low" not in {str(k) for k in flow["data_schema"].schema}


async def test_sms_keeps_the_temperature_sensor(hass, sms_serial):
    result = await _run_flow(hass, "sms_pro_700va", SMS_INPUT)
    await hass.async_block_till_done()
    assert "temperature_c" in _keys(hass, result["result"])


async def test_diagnostics_report_includes_raw_status_and_identification(hass, q1_serial):
    from custom_components.sms_nobreak.diagnostics import async_get_config_entry_diagnostics

    result = await _run_flow(hass, "tsshara_xpro_1800va", TSSHARA_INPUT)
    await hass.async_block_till_done()
    q1_serial.conn.read_until.return_value = b"#220.0 007 24.00 60.0\r"

    report = await async_get_config_entry_diagnostics(hass, result["result"])

    assert report["model"]["key"] == "tsshara_xpro_1800va"
    assert report["identification_replies"] == {
        "F": repr(b"#220.0 007 24.00 60.0\r"),
        "I": repr(b"#220.0 007 24.00 60.0\r"),
    }
    assert report["last_raw_status"] is not None
    assert report["last_parsed_status"]["battery_voltage"] == 24.4
