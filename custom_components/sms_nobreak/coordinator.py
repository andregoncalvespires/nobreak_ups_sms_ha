"""Serial API client and DataUpdateCoordinator for the Nobreak integration."""
from __future__ import annotations

import logging
import threading
from datetime import timedelta

import serial

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .models import UpsModel
from .protocols import ProtocolError, UpsProtocol, UpsStatus

_LOGGER = logging.getLogger(__name__)

SERIAL_TIMEOUT = 3  # seconds


class SmsNobreakApi:
    """Thin synchronous wrapper around the serial link.

    All methods are blocking and must be called via
    hass.async_add_executor_job from the event loop. The coordinator's
    periodic status poll and button presses run on independent executor
    threads, so every access to the underlying serial.Serial object is
    guarded by ``_lock`` - pyserial does not serialize concurrent
    read/write calls on its own, and two threads hitting the port at once
    is exactly what produces pyserial's "device disconnected or multiple
    access on port" error.

    The frames and the reply format come from ``protocol``, so the same
    class drives every supported UPS family.
    """

    def __init__(self, port: str, baudrate: int, protocol: UpsProtocol) -> None:
        self._port = port
        self._baudrate = baudrate
        self._protocol = protocol
        self._conn: serial.Serial | None = None
        self._lock = threading.Lock()
        self.last_raw: bytes | None = None

    def _ensure_open(self) -> serial.Serial:
        if self._conn is None or not self._conn.is_open:
            _LOGGER.debug("Abrindo %s a %s baud", self._port, self._baudrate)
            self._conn = serial.Serial(
                self._port,
                self._baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=SERIAL_TIMEOUT,
            )
        return self._conn

    def _write_only(self, frame: bytes) -> None:
        """Send a command that has no synchronous status-shaped reply.

        Used for the test/stop commands, which are fire-and-forget; only the
        status query is request/response. Not blocking on a read here also
        shrinks the window in which a concurrent status poll could collide
        with this call. Any stray reply is discarded by the input-buffer
        reset that precedes the next status query.
        """
        with self._lock:
            try:
                conn = self._ensure_open()
                _LOGGER.debug("TX (comando) %r", frame)
                conn.write(frame)
            except serial.SerialException:
                self.close()
                raise

    def _request_status(self) -> bytes:
        with self._lock:
            try:
                conn = self._ensure_open()
                conn.reset_input_buffer()
                frame = self._protocol.frame_status()
                _LOGGER.debug("TX (status) %r", frame)
                conn.write(frame)
                raw = self._protocol.read_response(conn)
                _LOGGER.debug("RX (status) %r", raw)
                self.last_raw = raw
                return raw
            except serial.SerialException:
                self.close()
                raise

    def probe(self) -> dict[str, bytes]:
        """Send the protocol's read-only identification queries (F, I on Megatec).

        Returns the raw replies by query name; empty for protocols without
        any. Never raises for a silent device: a missing reply is ``b''``.
        """
        results: dict[str, bytes] = {}
        for name, frame in self._protocol.diagnostic_queries():
            with self._lock:
                try:
                    conn = self._ensure_open()
                    conn.reset_input_buffer()
                    _LOGGER.debug("TX (diagnóstico %s) %r", name, frame)
                    conn.write(frame)
                    reply = conn.read_until(b"\r", 64)
                except serial.SerialException:
                    self.close()
                    raise
            _LOGGER.debug("RX (diagnóstico %s) %r", name, reply)
            results[name] = reply
        return results

    def query_status(self) -> UpsStatus:
        raw = self._request_status()
        try:
            status = self._protocol.parse_status(raw)
            _LOGGER.debug("Status interpretado: %s", status)
            return status
        except ProtocolError as err:
            _LOGGER.debug("Resposta rejeitada (%r): %s", raw, err)
            raise UpdateFailed(f"Resposta inválida ou vazia do nobreak: {err}") from err

    def start_test_10s(self) -> None:
        self._write_only(self._protocol.frame_test_10s())

    def start_test_5m(self) -> None:
        self._write_only(self._protocol.frame_test_5m())

    def start_test_until_low(self) -> None:
        self._write_only(self._protocol.frame_test_until_low())

    def stop_test(self) -> None:
        self._write_only(self._protocol.frame_stop_test())

    def close(self) -> None:
        if self._conn is not None and self._conn.is_open:
            self._conn.close()


class SmsNobreakCoordinator(DataUpdateCoordinator[UpsStatus]):
    """Polls the UPS on a timer and hands parsed status to entities."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: SmsNobreakApi,
        scan_interval: int,
        model: UpsModel,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )
        self.api = api
        self.model = model

    async def _async_update_data(self) -> UpsStatus:
        try:
            status = await self.hass.async_add_executor_job(self.api.query_status)
        except serial.SerialException as err:
            raise UpdateFailed(f"Erro de comunicação serial com o nobreak: {err}") from err
        if not self.model.reports_temperature:
            status.temperature_c = None
        return status
