"""Przełączniki: pojedyncze pasma LTE i Wi-Fi."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RouterConfigEntry, RouterCoordinator
from .entity import RouterEntity
from .helpers import band_name, wifi_band_name


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RouterConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SwitchEntity] = [
        LteBandSwitch(coordinator, band) for band in coordinator.supported_bands
    ]
    indexes = coordinator.wifi_radio_indexes
    if indexes:
        entities.append(WifiSwitch(coordinator, None))
        if len(indexes) > 1:
            entities.extend(WifiSwitch(coordinator, index) for index in indexes)
    async_add_entities(entities)


class LteBandSwitch(RouterEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RouterCoordinator, band: int) -> None:
        super().__init__(coordinator, f"lte_band_{band}")
        self._attr_translation_key = "lte_band"
        self._attr_translation_placeholders = {"band": band_name(band)}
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


class WifiSwitch(RouterEntity, SwitchEntity):
    """Wi-Fi routera: wszystkie nadajniki (index None) albo jeden zakres."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RouterCoordinator, index: str | None) -> None:
        super().__init__(coordinator, "wifi" if index is None else f"wifi_{index}")
        if index is not None:
            self._attr_translation_key = "wifi_band"
            self._attr_translation_placeholders = {"band": wifi_band_name(index)}
        self.index = index

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.wifi_enabled(self.index)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_wifi(True, self.index)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_wifi(False, self.index)
