"""The Nobreak (serial UPS) integration."""
from __future__ import annotations

import logging

import serial

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import (
    CONF_BATTERY_HIGH,
    CONF_BATTERY_LOW,
    CONF_BAUDRATE,
    CONF_MODEL,
    CONF_SCAN_INTERVAL,
    CONF_SERIAL_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .coordinator import SmsNobreakApi, SmsNobreakCoordinator
from .models import get_model
from .protocols import create_protocol

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    # Entries created before the model selection existed have no stored model
    # and are SMS PRO 700VA units (get_model handles that default).
    model = get_model(entry.data.get(CONF_MODEL))
    protocol = create_protocol(
        model.protocol,
        battery_low=entry.options.get(CONF_BATTERY_LOW, model.battery_voltage_low),
        battery_high=entry.options.get(CONF_BATTERY_HIGH, model.battery_voltage_high),
    )
    api = SmsNobreakApi(entry.data[CONF_SERIAL_PORT], entry.data[CONF_BAUDRATE], protocol)
    scan_interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    coordinator = SmsNobreakCoordinator(hass, api, scan_interval, model)

    await coordinator.async_config_entry_first_refresh()

    if _LOGGER.isEnabledFor(logging.DEBUG):
        # Com o debug ligado, registra as respostas cruas de F e I uma vez.
        try:
            await hass.async_add_executor_job(api.probe)
        except serial.SerialException as err:
            _LOGGER.debug("Sonda de diagnóstico falhou: %s", err)

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the entry when options (capacity, power factor, poll interval,
    battery voltage window) change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: SmsNobreakCoordinator = hass.data[DOMAIN].pop(entry.entry_id)
        await hass.async_add_executor_job(coordinator.api.close)
    return unload_ok
