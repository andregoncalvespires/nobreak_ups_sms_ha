"""Downloadable diagnostics for the Nobreak UPS integration."""
from __future__ import annotations

import dataclasses
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN


def _text(raw: bytes | None) -> str | None:
    return None if raw is None else repr(raw)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Model, configuration, last raw/parsed status and the F/I replies."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    api = coordinator.api
    model = coordinator.model

    try:
        probe = await hass.async_add_executor_job(api.probe)
        probe_error = None
    except Exception as err:  # noqa: BLE001 - a report must never fail
        probe, probe_error = {}, str(err)

    return {
        "model": {
            "key": model.key,
            "title": model.title,
            "protocol": model.protocol,
            "reports_temperature": model.reports_temperature,
        },
        "entry": {"data": dict(entry.data), "options": dict(entry.options)},
        "last_update_success": coordinator.last_update_success,
        "last_raw_status": _text(api.last_raw),
        "last_parsed_status": (
            dataclasses.asdict(coordinator.data) if coordinator.data else None
        ),
        "identification_replies": {name: _text(raw) for name, raw in probe.items()},
        "identification_error": probe_error,
    }
