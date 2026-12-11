"""Przycisk wyszukiwania sieci operatorów."""

from __future__ import annotations

import logging

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RouterConfigEntry, RouterCoordinator
from .entity import RouterEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RouterConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        [
            ScanNetworksButton(entry.runtime_data),
            RebootButton(entry.runtime_data),
            ForcePrimaryBandButton(entry.runtime_data),
        ]
    )


class RebootButton(RouterEntity, ButtonEntity):
    """Ponowne uruchomienie routera."""

    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RouterCoordinator) -> None:
        super().__init__(coordinator, "reboot")

    async def async_press(self) -> None:
        await self.coordinator.async_reboot()


class ScanNetworksButton(RouterEntity, ButtonEntity):
    """Wyszukuje sieci w tle; wynik trafia do czujnika "Dostępne sieci"."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RouterCoordinator) -> None:
        super().__init__(coordinator, "scan_networks")

    async def async_press(self) -> None:
        if self.coordinator.scanning:
            raise HomeAssistantError("Wyszukiwanie sieci już trwa")

        async def scan() -> None:
            try:
                await self.coordinator.async_scan_networks()
            except HomeAssistantError as err:
                _LOGGER.warning("%s", err)

        # Skanowanie trwa minuty: nie blokuj interfejsu na czas jego trwania
        self.coordinator.config_entry.async_create_background_task(
            self.hass, scan(), "huawei_lte_router_scan_networks"
        )


class ForcePrimaryBandButton(RouterEntity, ButtonEntity):
    """Wymusza pasmo wybrane na liście "Preferowane pasmo główne".

    Trwa do kilku minut i działa w tle; wynik jest w dzienniku, a czujnik
    "Pasmo główne" pokazuje efekt. W trakcie internet znika na kilkanaście sekund.
    """

    def __init__(self, coordinator: RouterCoordinator) -> None:
        super().__init__(coordinator, "force_primary_band")

    @property
    def available(self) -> bool:
        return (
            super().available
            and self.coordinator.preferred_primary_band is not None
            and not self.coordinator.forcing
        )

    async def async_press(self) -> None:
        band = self.coordinator.preferred_primary_band
        if band is None:
            raise HomeAssistantError("Najpierw wybierz preferowane pasmo główne")
        if self.coordinator.forcing:
            raise HomeAssistantError("Wymuszanie pasma głównego już trwa")

        async def force() -> None:
            try:
                result = await self.coordinator.async_force_primary_band(band)
            except HomeAssistantError as err:
                _LOGGER.warning("Wymuszanie pasma głównego B%s: %s", band, err)
                return
            log = _LOGGER.info if result["success"] else _LOGGER.warning
            log("Wymuszanie pasma głównego B%s: %s", band, result["message"])

        self.coordinator.config_entry.async_create_background_task(
            self.hass, force(), "huawei_lte_router_force_primary_band"
        )
