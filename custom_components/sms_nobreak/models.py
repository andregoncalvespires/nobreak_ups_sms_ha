"""Catalog of the UPS models this integration knows about.

Users pick a brand/model in the config flow instead of a protocol; the model
carries the protocol and sensible defaults (serial speed, rated VA, power
factor, battery voltage window). Every default stays editable in the UI.

To add a model, append an ``UpsModel`` to ``MODELS``. Models that speak an
already supported protocol need no new code.
"""
from __future__ import annotations

from dataclasses import dataclass

from .const import DEFAULT_MODEL
from .protocols import PROTOCOL_MEGATEC_Q1, PROTOCOL_SMS_BINARY


@dataclass(frozen=True)
class UpsModel:
    key: str
    brand: str
    name: str
    protocol: str
    baudrate: int = 2400
    capacity_va: int = 700
    power_factor: float = 0.7
    # Only used by protocols that estimate the battery level from voltage.
    battery_voltage_low: float | None = None
    battery_voltage_high: float | None = None
    # Some UPSes send a constant placeholder (25.0) in the temperature field.
    # For those, the temperature sensor is not created.
    reports_temperature: bool = True

    @property
    def title(self) -> str:
        return f"{self.brand} {self.name}"

    @property
    def uses_battery_voltage_window(self) -> bool:
        return self.protocol == PROTOCOL_MEGATEC_Q1


# Voltage window of a 24 V bank (2 x 12 V), the same one NUT reports for the
# TS Shara XPro line: 20.8 V (empty) to 26.0 V (full, floating).
_BANK_24V = {"battery_voltage_low": 20.8, "battery_voltage_high": 26.0}

MODELS: dict[str, UpsModel] = {
    model.key: model
    for model in (
        UpsModel(
            key="sms_pro_700va",
            brand="SMS",
            name="PRO 700VA",
            protocol=PROTOCOL_SMS_BINARY,
            capacity_va=700,
            power_factor=0.7,
        ),
        UpsModel(
            key="tsshara_xpro_1800va",
            brand="TS Shara",
            name="XPro Senoidal 1800VA",
            protocol=PROTOCOL_MEGATEC_Q1,
            capacity_va=1800,
            # Confirme na etiqueta do nobreak (potência em W / VA).
            power_factor=0.7,
            # Em alguns aparelhos o campo vem fixo em 25.0; em outros (ex.: vídeo
            # com NUT) mostra o valor real. Mantemos o sensor para o usuário avaliar.
            reports_temperature=True,
            **_BANK_24V,
        ),
        UpsModel(
            key="megatec_generic",
            brand="Outro",
            name="Genérico (protocolo Megatec Q1)",
            protocol=PROTOCOL_MEGATEC_Q1,
            capacity_va=1000,
            power_factor=0.7,
            **_BANK_24V,
        ),
    )
}


def get_model(key: str | None) -> UpsModel:
    """Return the model for ``key``; entries created before models existed
    (no stored key) are SMS PRO 700VA units."""
    return MODELS.get(key or DEFAULT_MODEL, MODELS[DEFAULT_MODEL])
