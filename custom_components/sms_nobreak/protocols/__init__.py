"""UPS protocol implementations and the factory that creates them."""
from __future__ import annotations

from .base import ProtocolError, UpsProtocol, UpsStatus
from .megatec_q1 import MegatecQ1Protocol
from .sms_binary import SmsBinaryProtocol

PROTOCOL_SMS_BINARY = SmsBinaryProtocol.key
PROTOCOL_MEGATEC_Q1 = MegatecQ1Protocol.key

__all__ = [
    "PROTOCOL_MEGATEC_Q1",
    "PROTOCOL_SMS_BINARY",
    "ProtocolError",
    "UpsProtocol",
    "UpsStatus",
    "create_protocol",
]


def create_protocol(
    key: str,
    battery_low: float | None = None,
    battery_high: float | None = None,
) -> UpsProtocol:
    """Build the protocol for ``key``.

    ``battery_low``/``battery_high`` only matter for protocols that have to
    estimate the battery level from its voltage (Megatec Q1).
    """
    if key == PROTOCOL_SMS_BINARY:
        return SmsBinaryProtocol()
    if key == PROTOCOL_MEGATEC_Q1:
        if battery_low is None or battery_high is None:
            raise ValueError("Megatec Q1 requer battery_low e battery_high")
        return MegatecQ1Protocol(battery_low, battery_high)
    raise ValueError(f"Protocolo desconhecido: {key}")
