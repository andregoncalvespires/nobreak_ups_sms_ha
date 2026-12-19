"""Buttons for the SMS Nobreak (serial UPS) integration."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import serial

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from homeassistant.helpers.event import async_call_later

from .const import DOMAIN
from .entity import build_device_info
from .coordinator import SmsNobreakApi, SmsNobreakCoordinator


# Segundos de espera antes de reler o status depois de um comando. O TS Shara não
# responde ao Q1 logo após receber T/T05/CT (o log mostrou resposta vazia e 3 s de
# timeout todas as vezes), o que derrubava as entidades por um ciclo.
POST_COMMAND_REFRESH_DELAY = 4


@dataclass(frozen=True, kw_only=True)
class SmsButtonDescription(ButtonEntityDescription):
    press_fn: Callable[[SmsNobreakApi], None]


BUTTON_TYPES: tuple[SmsButtonDescription, ...] = (
    SmsButtonDescription(
        key="start_test_10s",
        translation_key="start_test_10s",
        press_fn=lambda api: api.start_test_10s(),
    ),
    SmsButtonDescription(
        key="start_test_5m",
        translation_key="start_test_5m",
        press_fn=lambda api: api.start_test_5m(),
    ),
    SmsButtonDescription(
        key="start_test_until_low",
        translation_key="start_test_until_low",
        press_fn=lambda api: api.start_test_until_low(),
    ),
    SmsButtonDescription(
        key="stop_test",
        translation_key="stop_test",
        press_fn=lambda api: api.stop_test(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: SmsNobreakCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SmsButton(coordinator, entry, description) for description in BUTTON_TYPES
    )


class SmsButton(ButtonEntity):
    entity_description: SmsButtonDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SmsNobreakCoordinator,
        entry: ConfigEntry,
        description: SmsButtonDescription,
    ) -> None:
        self._coordinator = coordinator
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = build_device_info(entry, coordinator)

    async def async_press(self) -> None:
        try:
            await self.hass.async_add_executor_job(
                self.entity_description.press_fn, self._coordinator.api
            )
        except serial.SerialException as err:
            raise HomeAssistantError(
                f"Falha ao enviar o comando para o nobreak (porta serial): {err}"
            ) from err

        async def _refresh(_now) -> None:
            await self._coordinator.async_request_refresh()

        async_call_later(self.hass, POST_COMMAND_REFRESH_DELAY, _refresh)
