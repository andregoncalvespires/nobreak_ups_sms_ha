"""The API layer must serialize access to the shared serial port."""
from __future__ import annotations

import threading
import time
from unittest.mock import patch

import pytest
import serial
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.sms_nobreak.coordinator import SmsNobreakApi
from custom_components.sms_nobreak.protocols import PROTOCOL_MEGATEC_Q1, create_protocol

from .conftest import Q1_REPLY, make_serial


def _api() -> SmsNobreakApi:
    protocol = create_protocol(PROTOCOL_MEGATEC_Q1, battery_low=20.8, battery_high=26.0)
    return SmsNobreakApi("/dev/ttyACM0", 2400, protocol)


def test_poll_and_button_presses_never_touch_the_port_at_the_same_time():
    state = {"busy": False, "overlap": False}
    guard = threading.Lock()

    def slow(result):
        def _call(*_args, **_kwargs):
            with guard:
                if state["busy"]:
                    state["overlap"] = True
                state["busy"] = True
            time.sleep(0.02)  # give a race the chance to show up
            with guard:
                state["busy"] = False
            return result

        return _call

    cls = make_serial(q1=Q1_REPLY)
    cls.conn.write.side_effect = slow(None)
    cls.conn.read_until.side_effect = slow(Q1_REPLY)

    with patch("serial.Serial", cls):
        api = _api()
        poller = threading.Thread(target=lambda: [api.query_status() for _ in range(8)])
        presser = threading.Thread(target=lambda: [api.start_test_5m() for _ in range(8)])
        poller.start(); presser.start()
        poller.join(); presser.join()

    assert state["overlap"] is False


def test_invalid_reply_becomes_update_failed():
    with patch("serial.Serial", make_serial(q1=b"garbage\r")):
        with pytest.raises(UpdateFailed):
            _api().query_status()


def test_serial_error_closes_the_port_so_the_next_call_reopens_it():
    cls = make_serial(q1=Q1_REPLY)
    cls.conn.write.side_effect = [serial.SerialException("unplugged"), None]
    with patch("serial.Serial", cls):
        api = _api()
        with pytest.raises(serial.SerialException):
            api.start_test_10s()
        cls.conn.close.assert_called_once()
        cls.conn.is_open = False  # what a real closed port reports
        api.start_test_10s()  # reopens instead of reusing the broken handle
        assert cls.call_count == 2


def test_probe_sends_f_and_i_and_returns_the_raw_replies():
    cls = make_serial(q1=b"#220.0 007 24.00 60.0\r")
    with patch("serial.Serial", cls):
        results = _api().probe()
    assert set(results) == {"F", "I"}
    assert results["F"] == b"#220.0 007 24.00 60.0\r"
    sent = [c.args[0] for c in cls.conn.write.call_args_list]
    assert sent == [b"F\r", b"I\r"]


def test_silent_device_gives_empty_probe_replies_instead_of_raising():
    with patch("serial.Serial", make_serial(q1=b"")):
        assert _api().probe() == {"F": b"", "I": b""}


def test_last_raw_keeps_the_latest_status_reply():
    with patch("serial.Serial", make_serial(q1=Q1_REPLY)):
        api = _api()
        api.query_status()
    assert api.last_raw == Q1_REPLY
