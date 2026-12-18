"""SMS binary protocol (Megatec/Voltronic-style framing, binary payload).

Command frame:  <cmd_byte> <4 param bytes> <checksum> 0x0D
Status frame:   0x3D <7 x 2-byte fields> <flags byte> <reserved byte> 0x0D

Reverse-engineered from the original Node-RED flow. The checksum is the
two's complement of the sum of every preceding byte.
"""
from __future__ import annotations

from typing import Any

from .base import ProtocolError, UpsProtocol, UpsStatus

CMD_STATUS = 0x51  # 'Q' - query status
CMD_UPS_NAME = 0x49  # 'I' - query UPS identification (not wired to an entity)
CMD_TEST = 0x54  # 'T' - start battery test (duration in param bytes)
CMD_STOP_TEST = 0x44  # 'D' - cancel test
CMD_TEST_UNTIL_LOW = 0x4C  # 'L' - run on battery until low

TEST_10S_PARAMS = bytes.fromhex("00100000")
# Duration encoding for CMD_TEST is the target minutes * 100 (hundredths of
# a minute), big-endian in the first two param bytes. Confirmed on real
# hardware: raw word 300 ran for exactly 180 s (3.00 min), so a true
# 5 minute test is 500 (0x01F4).
TEST_5M_PARAMS = bytes.fromhex("01f40000")

STATUS_FRAME_LENGTH = 18


def _checksum(payload: bytes) -> int:
    return (0x100 - (sum(payload) % 0x100)) & 0xFF


def build_command(cmd_byte: int, param_bytes: bytes = b"\xff\xff\xff\xff") -> bytes:
    """Build a full command frame, including checksum and terminator."""
    body = bytes([cmd_byte]) + param_bytes
    return body + bytes([_checksum(body)]) + b"\x0d"


class SmsBinaryProtocol(UpsProtocol):
    key = "sms_binary"

    def frame_status(self) -> bytes:
        return build_command(CMD_STATUS)

    def read_response(self, conn: Any) -> bytes:
        return conn.read(STATUS_FRAME_LENGTH)

    def parse_status(self, raw: bytes) -> UpsStatus:
        if not raw or len(raw) < STATUS_FRAME_LENGTH:
            raise ProtocolError(f"Resposta curta ou vazia: {raw!r}")
        if raw[0] != 0x3D or raw[STATUS_FRAME_LENGTH - 1] != 0x0D:
            raise ProtocolError(f"Quadro de status inválido: {raw!r}")

        def word(offset: int) -> int:
            return int.from_bytes(raw[offset : offset + 2], "big")

        flags = raw[15]

        return UpsStatus(
            last_input_vac=word(1) / 10,
            input_vac=word(3) / 10,
            output_vac=word(5) / 10,
            output_power_percent=word(7) / 10,
            output_hz=word(9) / 10,
            battery_level=word(11) / 10,
            temperature_c=word(13) / 10,
            battery_in_use=bool((flags >> 7) & 1),
            battery_low=bool((flags >> 6) & 1),
            bypass=bool((flags >> 5) & 1),
            boost=bool((flags >> 4) & 1),
            ups_ok=bool((flags >> 3) & 1),
            test_active=bool((flags >> 2) & 1),
            shutdown_active=bool((flags >> 1) & 1),
            beep_on=bool(flags & 1),
        )

    def frame_test_10s(self) -> bytes:
        return build_command(CMD_TEST, TEST_10S_PARAMS)

    def frame_test_5m(self) -> bytes:
        return build_command(CMD_TEST, TEST_5M_PARAMS)

    def frame_test_until_low(self) -> bytes:
        return build_command(CMD_TEST_UNTIL_LOW)

    def frame_stop_test(self) -> bytes:
        return build_command(CMD_STOP_TEST)
