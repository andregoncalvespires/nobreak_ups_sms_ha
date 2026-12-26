"""Megatec "Q1" ASCII protocol, used by many USB/serial UPSes (e.g. TS Shara).

Status request:  ``Q1\\r``
Status reply:    ``(MMM.M NNN.N PPP.P QQQ RR.R SS.S TT.T b7b6b5b4b3b2b1b0\\r``

  MMM.M  input voltage            NNN.N  input voltage of the last fault
  PPP.P  output voltage           QQQ    output load, %
  RR.R   output frequency, Hz     SS.S   battery voltage
  TT.T   temperature, C           bits   status flags (see _parse_flags)

Commands (no reply is expected, they are fire-and-forget):
  ``T\\r`` 10 s test   ``T<nn>\\r`` test for nn minutes   ``TL\\r`` test until
  battery low         ``CT\\r`` cancel test

The protocol does not report the battery level in percent, so it is
estimated from the battery voltage using a low/high voltage window that the
caller provides (it depends on the battery bank, e.g. 24 V).
"""
from __future__ import annotations

from typing import Any

from .base import ProtocolError, UpsProtocol, UpsStatus

# Longest reply is ~47 characters; bound the read so a noisy line can't block.
MAX_REPLY_LENGTH = 64


def _float_or_none(value: str) -> float | None:
    """Q1 reports "NA" / "--.-" for fields a given model does not measure."""
    try:
        return float(value)
    except ValueError:
        return None


def estimate_battery_level(
    voltage: float | None, low: float, high: float
) -> float | None:
    """Linear estimate of the charge (0-100 %) from the battery voltage."""
    if voltage is None or high <= low:
        return None
    level = (voltage - low) / (high - low) * 100
    return round(min(100.0, max(0.0, level)), 1)


class MegatecQ1Protocol(UpsProtocol):
    key = "megatec_q1"

    def __init__(self, battery_low: float, battery_high: float) -> None:
        self._battery_low = battery_low
        self._battery_high = battery_high

    def frame_status(self) -> bytes:
        return b"Q1\r"

    def read_response(self, conn: Any) -> bytes:
        return conn.read_until(b"\r", MAX_REPLY_LENGTH)

    def parse_status(self, raw: bytes) -> UpsStatus:
        text = raw.decode("ascii", errors="ignore").strip()
        if not text.startswith("("):
            raise ProtocolError(f"Resposta Q1 inválida ou vazia: {raw!r}")

        parts = text[1:].split()
        if len(parts) < 8:
            raise ProtocolError(f"Resposta Q1 com campos faltando: {raw!r}")

        flags = parts[7]
        if len(flags) != 8 or set(flags) - {"0", "1"}:
            raise ProtocolError(f"Flags Q1 inválidos: {raw!r}")
        bits = [c == "1" for c in flags]  # bits[0] is b7 ... bits[7] is b0

        battery_voltage = _float_or_none(parts[5])

        return UpsStatus(
            input_vac=_float_or_none(parts[0]),
            last_input_vac=_float_or_none(parts[1]),
            output_vac=_float_or_none(parts[2]),
            output_power_percent=_float_or_none(parts[3]),
            output_hz=_float_or_none(parts[4]),
            battery_voltage=battery_voltage,
            battery_level=estimate_battery_level(
                battery_voltage, self._battery_low, self._battery_high
            ),
            temperature_c=_float_or_none(parts[6]),
            battery_in_use=bits[0],  # b7: utility fail (running on battery)
            battery_low=bits[1],  # b6: battery low
            bypass_or_boost=bits[2],  # b5: bypass/boost/buck active
            ups_ok=not bits[3],  # b4: UPS failed
            # b3 is the UPS type (standby/line-interactive vs online): unused
            test_active=bits[5],  # b2: test in progress
            shutdown_active=bits[6],  # b1: shutdown active
            beep_on=bits[7],  # b0: beeper on
        )

    def diagnostic_queries(self) -> list[tuple[str, bytes]]:
        # F: rated voltage, current, battery voltage and frequency.
        # I: manufacturer, model and firmware version.
        return [("F", b"F\r"), ("I", b"I\r")]

    def frame_test_10s(self) -> bytes:
        return b"T\r"

    def frame_test_5m(self) -> bytes:
        return b"T05\r"

    def frame_test_until_low(self) -> bytes:
        return b"TL\r"

    def frame_stop_test(self) -> bytes:
        return b"CT\r"
