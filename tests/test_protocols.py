"""Tests for the protocol layer and model catalog (no Home Assistant needed).

Run with:  python -m pytest tests
"""
from __future__ import annotations

import pathlib
import sys
import types

import pytest

# Register the package without executing its __init__ (which imports Home
# Assistant), so the pure-Python protocol modules can be imported on their own.
_PKG_DIR = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "sms_nobreak"
_pkg = types.ModuleType("sms_nobreak")
_pkg.__path__ = [str(_PKG_DIR)]
sys.modules.setdefault("sms_nobreak", _pkg)

from sms_nobreak.models import MODELS, get_model  # noqa: E402
from sms_nobreak.protocols import (  # noqa: E402
    PROTOCOL_MEGATEC_Q1,
    PROTOCOL_SMS_BINARY,
    ProtocolError,
    create_protocol,
)
from sms_nobreak.protocols.megatec_q1 import estimate_battery_level  # noqa: E402


class FakeConn:
    """Minimal stand-in for serial.Serial."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self.read_calls: list = []
        self.read_until_calls: list = []

    def read(self, size: int) -> bytes:
        self.read_calls.append(size)
        return self._data[:size]

    def read_until(self, expected: bytes, size: int | None = None) -> bytes:
        self.read_until_calls.append((expected, size))
        end = self._data.find(expected)
        return self._data[: end + len(expected)] if end >= 0 else self._data


# --------------------------------------------------------------------- SMS --


def test_sms_frames_match_original_flow_bytes():
    p = create_protocol(PROTOCOL_SMS_BINARY)
    assert p.frame_status().hex() == "51ffffffffb30d"
    assert p.frame_test_10s().hex() == "54001000009c0d"
    assert p.frame_stop_test().hex() == "44ffffffffc00d"
    assert p.frame_test_until_low().hex() == "4cffffffffb80d"


def test_sms_5min_test_is_500_centiminutes():
    # 300 (the original value) ran for 180 s on real hardware; 500 = 5.00 min.
    assert create_protocol(PROTOCOL_SMS_BINARY).frame_test_5m().hex() == "5401f40000b70d"


def _sms_frame(flags: int) -> bytes:
    words = [2200, 2200, 2200, 500, 600, 900, 250]
    body = b"".join(w.to_bytes(2, "big") for w in words)
    return b"\x3d" + body + bytes([flags, 0, 0x0D])


def test_sms_parse_status():
    s = create_protocol(PROTOCOL_SMS_BINARY).parse_status(_sms_frame(0b10000001))
    assert (s.last_input_vac, s.input_vac, s.output_vac) == (220.0, 220.0, 220.0)
    assert (s.output_power_percent, s.output_hz) == (50.0, 60.0)
    assert (s.battery_level, s.temperature_c) == (90.0, 25.0)
    assert s.battery_in_use and s.beep_on
    assert not (s.battery_low or s.test_active or s.shutdown_active)
    assert s.bypass is False and s.boost is False
    assert s.bypass_or_boost is None and s.battery_voltage is None


@pytest.mark.parametrize("raw", [b"", b"\x3d\x00", b"\x00" * 18, b"\x3d" + b"\x00" * 16 + b"\x00"])
def test_sms_rejects_invalid_frames(raw):
    with pytest.raises(ProtocolError):
        create_protocol(PROTOCOL_SMS_BINARY).parse_status(raw)


def test_sms_reads_fixed_length():
    conn = FakeConn(_sms_frame(0))
    create_protocol(PROTOCOL_SMS_BINARY).read_response(conn)
    assert conn.read_calls == [18]


# ------------------------------------------------------------- Megatec Q1 --


def _q1():
    return create_protocol(PROTOCOL_MEGATEC_Q1, battery_low=20.8, battery_high=26.0)


def test_q1_frames():
    p = _q1()
    assert p.frame_status() == b"Q1\r"
    assert p.frame_test_10s() == b"T\r"
    assert p.frame_test_5m() == b"T05\r"
    assert p.frame_test_until_low() == b"TL\r"
    assert p.frame_stop_test() == b"CT\r"


def test_q1_parse_normal_status():
    raw = b"(230.0 228.5 229.0 015 60.0 24.40 28.0 00001001\r"
    s = _q1().parse_status(raw)
    assert s.input_vac == 230.0
    assert s.last_input_vac == 228.5
    assert s.output_vac == 229.0
    assert s.output_power_percent == 15.0
    assert s.output_hz == 60.0
    assert s.battery_voltage == 24.4
    assert s.temperature_c == 28.0
    assert s.battery_level == 69.2  # (24.4-20.8)/(26.0-20.8)
    assert s.ups_ok is True
    assert not (s.battery_in_use or s.battery_low or s.test_active or s.shutdown_active)
    assert s.beep_on is True
    assert s.bypass_or_boost is False
    assert s.bypass is None and s.boost is None


def test_q1_parse_flags_map_to_the_right_bits():
    # b7 utility fail, b6 battery low, b5 bypass/boost, b4 UPS failed,
    # b2 test in progress, b1 shutdown active, b0 beeper on
    def parse(bits: str):
        return _q1().parse_status(f"(230.0 230.0 230.0 010 60.0 24.0 25.0 {bits}\r".encode())

    assert parse("10000000").battery_in_use
    assert parse("01000000").battery_low
    assert parse("00100000").bypass_or_boost
    assert parse("00010000").ups_ok is False
    assert parse("00000100").test_active
    assert parse("00000010").shutdown_active
    assert parse("00000001").beep_on
    only_type_bit = parse("00001000")  # b3 = UPS type, must not flip anything
    assert not any(
        [
            only_type_bit.battery_in_use,
            only_type_bit.battery_low,
            only_type_bit.bypass_or_boost,
            only_type_bit.test_active,
            only_type_bit.shutdown_active,
            only_type_bit.beep_on,
        ]
    )
    assert only_type_bit.ups_ok is True


def test_q1_unmeasured_fields_become_none():
    s = _q1().parse_status(b"(230.0 230.0 230.0 010 60.0 24.0 NA 00001000\r")
    assert s.temperature_c is None
    assert s.battery_voltage == 24.0


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"NAK\r",
        b"230.0 230.0 230.0 010 60.0 24.0 25.0 00001000\r",  # no leading "("
        b"(230.0 230.0 230.0 010 60.0 24.0 25.0\r",  # flags missing
        b"(230.0 230.0 230.0 010 60.0 24.0 25.0 0000100\r",  # 7 flag bits
        b"(230.0 230.0 230.0 010 60.0 24.0 25.0 0000100x\r",  # not binary
    ],
)
def test_q1_rejects_invalid_replies(raw):
    with pytest.raises(ProtocolError):
        _q1().parse_status(raw)


def test_q1_reads_until_carriage_return_with_a_bound():
    conn = FakeConn(b"(230.0 230.0 230.0 010 60.0 24.0 25.0 00001000\rJUNK")
    raw = _q1().read_response(conn)
    assert raw.endswith(b"\r") and b"JUNK" not in raw
    assert conn.read_until_calls == [(b"\r", 64)]


def test_battery_level_estimate_is_clamped_and_handles_missing_voltage():
    assert estimate_battery_level(23.4, 20.8, 26.0) == 50.0
    assert estimate_battery_level(27.4, 20.8, 26.0) == 100.0
    assert estimate_battery_level(19.0, 20.8, 26.0) == 0.0
    assert estimate_battery_level(None, 20.8, 26.0) is None
    assert estimate_battery_level(24.0, 26.0, 26.0) is None  # degenerate window


def test_q1_uses_custom_battery_window():
    p = create_protocol(PROTOCOL_MEGATEC_Q1, battery_low=31.2, battery_high=39.0)  # 36 V bank
    s = p.parse_status(b"(230.0 230.0 230.0 010 60.0 35.10 25.0 00001000\r")
    assert s.battery_level == 50.0


def test_q1_factory_requires_battery_window():
    with pytest.raises(ValueError):
        create_protocol(PROTOCOL_MEGATEC_Q1)
    with pytest.raises(ValueError):
        create_protocol("nao_existe")


# ------------------------------------------------------------------ models --


def test_every_model_resolves_to_a_working_protocol():
    for model in MODELS.values():
        protocol = create_protocol(
            model.protocol, model.battery_voltage_low, model.battery_voltage_high
        )
        assert protocol.frame_status()
        assert model.uses_battery_voltage_window == (model.protocol == PROTOCOL_MEGATEC_Q1)
        if model.uses_battery_voltage_window:
            assert model.battery_voltage_low < model.battery_voltage_high


def test_entries_without_a_stored_model_are_sms_pro_700va():
    assert get_model(None).key == "sms_pro_700va"
    assert get_model("chave_desconhecida").key == "sms_pro_700va"
    assert get_model("tsshara_xpro_1800va").brand == "TS Shara"


def test_megatec_diagnostic_queries_are_f_and_i_and_sms_has_none():
    q1 = create_protocol(PROTOCOL_MEGATEC_Q1, battery_low=20.8, battery_high=26.0)
    assert q1.diagnostic_queries() == [("F", b"F\r"), ("I", b"I\r")]
    assert create_protocol(PROTOCOL_SMS_BINARY, battery_low=None, battery_high=None).diagnostic_queries() == []


def test_only_the_tsshara_model_hides_the_temperature():
    assert MODELS["tsshara_xpro_1800va"].reports_temperature is False
    assert MODELS["sms_pro_700va"].reports_temperature is True
    assert MODELS["megatec_generic"].reports_temperature is True
