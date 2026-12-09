"""Czujniki binarne: agregacja pasm (LTE+), połączenie i roaming."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RouterConfigEntry, RouterCoordinator
from .entity import RouterEntity
from .helpers import CA_NETWORK_TYPES


@dataclass(frozen=True, kw_only=True)
class RouterBinarySensorDescription(BinarySensorEntityDescription):
    value_fn: Callable[[RouterCoordinator], bool | None]


def _status(key: str) -> Callable[[RouterCoordinator], str | None]:
    def get(c: RouterCoordinator) -> str | None:
        value = c.section("status").get(key)
        return None if value in (None, "") else str(value)

    return get


def _carrier_aggregation(c: RouterCoordinator) -> bool | None:
    code = _status("CurrentNetworkTypeEx")(c)
    return None if code is None else code in CA_NETWORK_TYPES


def _connected(c: RouterCoordinator) -> bool | None:
    code = _status("ConnectionStatus")(c)
    return None if code is None else code == "901"


def _roaming(c: RouterCoordinator) -> bool | None:
    code = _status("RoamingStatus")(c)
    return None if code is None else code == "1"


BINARY_SENSORS = (
    RouterBinarySensorDescription(key="carrier_aggregation", value_fn=_carrier_aggregation),
    RouterBinarySensorDescription(
        key="connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        value_fn=_connected,
    ),
    RouterBinarySensorDescription(key="roaming", value_fn=_roaming),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RouterConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(RouterBinarySensor(coordinator, d) for d in BINARY_SENSORS)


class RouterBinarySensor(RouterEntity, BinarySensorEntity):
    entity_description: RouterBinarySensorDescription

    def __init__(
        self, coordinator: RouterCoordinator, description: RouterBinarySensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator)
