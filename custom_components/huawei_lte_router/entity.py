"""Wspólna klasa encji routera."""

from __future__ import annotations

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import RouterCoordinator


class RouterEntity(CoordinatorEntity[RouterCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: RouterCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.unique_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = coordinator.device_info
