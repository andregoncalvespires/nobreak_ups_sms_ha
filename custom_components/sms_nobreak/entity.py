"""Shared entity helpers for the Nobreak integration."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN
from .coordinator import SmsNobreakCoordinator


def build_device_info(entry: ConfigEntry, coordinator: SmsNobreakCoordinator) -> DeviceInfo:
    """Device card shown in Home Assistant, named after the selected model."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer=coordinator.model.brand,
        model=coordinator.model.name,
    )
