"""Fixtures for the integration tests (need pytest-homeassistant-custom-component)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

Q1_REPLY = b"(230.0 228.5 229.0 015 60.0 24.40 28.0 00001001\r"


def sms_reply() -> bytes:
    words = [2200, 2200, 2200, 500, 600, 900, 250]
    return b"\x3d" + b"".join(w.to_bytes(2, "big") for w in words) + bytes([0b00001001, 0, 0x0D])


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components/sms_nobreak."""
    yield


@pytest.fixture(autouse=True)
def fake_port_discovery():
    with patch(
        "custom_components.sms_nobreak.config_flow._discover_ports",
        return_value={"/dev/ttyACM0": "/dev/ttyACM0 – STMicroelectronics"},
    ):
        yield


def make_serial(*, q1: bytes | None = None, sms: bytes | None = None) -> MagicMock:
    """A fake serial.Serial class whose single instance answers status requests."""
    conn = MagicMock()
    conn.is_open = True
    conn.__enter__.return_value = conn
    conn.read_until.return_value = q1 if q1 is not None else b""
    conn.read.return_value = sms if sms is not None else b""
    cls = MagicMock(return_value=conn)
    cls.conn = conn
    return cls


@pytest.fixture
def q1_serial():
    cls = make_serial(q1=Q1_REPLY)
    with patch("serial.Serial", cls):
        yield cls


@pytest.fixture
def sms_serial():
    cls = make_serial(sms=sms_reply())
    with patch("serial.Serial", cls):
        yield cls
