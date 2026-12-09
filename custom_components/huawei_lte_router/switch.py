"""Przełączniki pojedynczych pasm LTE."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RouterConfigEntry, RouterCoordinator
from .entity import RouterEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RouterConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(LteBandSwitch(coordinator, band) for band in coordinator.supported_bands)


class LteBandSwitch(RouterEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RouterCoordinator, band: int) -> None:
        super().__init__(coordinator, f"lte_band_{band}")
        self._attr_translation_key = "lte_band"
        self._attr_translation_placeholders = {"band": f"B{band}"}
        self.band = band

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.lte_mask is None:
            return None
        return self.band in self.coordinator.enabled_bands

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_toggle_band(self.band, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_toggle_band(self.band, False)
