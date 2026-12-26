"""Common types and interface shared by every UPS protocol implementation.

This module (and the other modules in this package) must not import
anything from Home Assistant, so the protocol logic can be unit-tested on
its own with a fake serial port.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


class ProtocolError(Exception):
    """The device answered, but not with a valid frame for this protocol."""


@dataclass
class UpsStatus:
    """Protocol-independent snapshot of the UPS state.

    Fields a protocol cannot provide are ``None``; the entity platforms
    skip creating entities for values that are ``None`` on the first read.
    """

    last_input_vac: float | None
    input_vac: float | None
    output_vac: float | None
    output_power_percent: float | None
    output_hz: float | None
    battery_level: float | None
    temperature_c: float | None
    battery_in_use: bool
    battery_low: bool
    ups_ok: bool
    test_active: bool
    shutdown_active: bool
    beep_on: bool
    # Only some protocols distinguish bypass from boost (SMS binary), others
    # report a single "bypass/boost/buck active" flag (Megatec Q1).
    bypass: bool | None = None
    boost: bool | None = None
    bypass_or_boost: bool | None = None
    # Raw battery voltage, useful to calibrate the estimated battery level
    # on protocols that do not report a percentage.
    battery_voltage: float | None = None


class UpsProtocol(ABC):
    """Builds command frames and parses replies for one UPS protocol family.

    Implementations are stateless with respect to the serial link: the API
    layer owns the connection, the locking and the I/O ordering.
    """

    key: str

    @abstractmethod
    def frame_status(self) -> bytes:
        """Frame that requests the status."""

    @abstractmethod
    def read_response(self, conn: Any) -> bytes:
        """Read one status reply from an open ``serial.Serial``."""

    @abstractmethod
    def parse_status(self, raw: bytes) -> UpsStatus:
        """Parse a status reply; raise ``ProtocolError`` if it is invalid."""

    def diagnostic_queries(self) -> list[tuple[str, bytes]]:
        """Read-only identification queries as ``(name, frame)`` pairs.

        Used only for diagnostics (debug log and the downloadable report);
        protocols without such queries return an empty list.
        """
        return []

    @abstractmethod
    def frame_test_10s(self) -> bytes:
        """Frame that starts the short (~10 s) battery test."""

    @abstractmethod
    def frame_test_5m(self) -> bytes:
        """Frame that starts a 5 minute battery test."""

    @abstractmethod
    def frame_test_until_low(self) -> bytes:
        """Frame that starts a test that runs until the battery is low."""

    @abstractmethod
    def frame_stop_test(self) -> bytes:
        """Frame that cancels a running battery test."""
