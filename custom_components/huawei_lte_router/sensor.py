"""Czujniki: sygnał radiowy, sieć operatora, pasma LTE i transfer."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfDataRate,
    UnitOfFrequency,
    UnitOfInformation,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import RouterConfigEntry, RouterCoordinator
from .entity import RouterEntity
from .helpers import (
    CONNECTION_STATUSES,
    NETWORK_TYPES,
    RAT_NAMES,
    band_frequency,
    band_name,
    bands_display,
    frequency_mhz,
    integer,
    is_all_bands,
    mcs,
    number,
    tx_power,
)


@dataclass(frozen=True, kw_only=True)
class RouterSensorDescription(SensorEntityDescription):
    value_fn: Callable[[RouterCoordinator], Any]
    attrs_fn: Callable[[RouterCoordinator], dict[str, Any]] | None = None


def _signal(key: str, convert: Callable[[Any], Any] = number) -> Callable[[RouterCoordinator], Any]:
    return lambda c: convert(c.section("signal").get(key))


def _text(section: str, key: str) -> Callable[[RouterCoordinator], Any]:
    def get(c: RouterCoordinator) -> Any:
        value = c.section(section).get(key)
        return str(value).strip() or None if value is not None else None

    return get


def _band(c: RouterCoordinator) -> str | None:
    band = c.section("signal").get("band")
    number_ = integer(band)
    return band_name(number_) if number_ is not None else None


def _network_type(c: RouterCoordinator) -> str | None:
    code = c.section("status").get("CurrentNetworkTypeEx") or c.section("status").get(
        "CurrentNetworkType"
    )
    if code in (None, ""):
        return None
    return NETWORK_TYPES.get(str(code), str(code))


def _connection(c: RouterCoordinator) -> str | None:
    code = c.section("status").get("ConnectionStatus")
    if code in (None, ""):
        return None
    return CONNECTION_STATUSES.get(str(code), "other")


def _first(values: dict[str, Any]) -> Any:
    return next(iter(values.values()), None)


def _operator(c: RouterCoordinator) -> str | None:
    plmn = c.section("plmn")
    name = (plmn.get("FullName") or plmn.get("ShortName") or "").strip()
    return name or None


def _operator_attrs(c: RouterCoordinator) -> dict[str, Any]:
    plmn = c.section("plmn")
    register = c.section("register")
    return {
        "kod_sieci": plmn.get("Numeric"),
        "nazwa_skrocona": plmn.get("ShortName"),
        "technologia": RAT_NAMES.get(str(plmn.get("Rat") or ""), plmn.get("Rat")),
        "wybor_sieci": "ręczny" if str(register.get("Mode")) == "1" else "automatyczny",
    }


def _lte_bands(c: RouterCoordinator) -> str | None:
    mask = c.lte_mask
    if mask is None:
        return None
    if is_all_bands(mask, c.supported_bands):
        return "Wszystkie"
    return bands_display(c.enabled_bands) or None


def _lte_bands_attrs(c: RouterCoordinator) -> dict[str, Any]:
    return {
        "wlaczone": c.enabled_bands,
        "czestotliwosci": {
            f"B{band}": band_frequency(band) for band in c.enabled_bands
        },
        "obslugiwane": c.supported_bands,
        "maska": c.section("net_mode").get("LTEBand"),
    }


def _networks(c: RouterCoordinator) -> int | None:
    return len(c.networks) if c.networks is not None else None


def _networks_attrs(c: RouterCoordinator) -> dict[str, Any]:
    return {
        "sieci": c.networks or [],
        "ostatnie_wyszukiwanie": c.last_scan.isoformat() if c.last_scan else None,
        "wyszukiwanie_trwa": c.scanning,
    }


DIAG = EntityCategory.DIAGNOSTIC

SENSORS: tuple[RouterSensorDescription, ...] = (
    # --- sygnał ---
    RouterSensorDescription(
        key="rsrp",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_signal("rsrp"),
    ),
    RouterSensorDescription(
        key="rsrq",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_signal("rsrq"),
    ),
    RouterSensorDescription(
        key="rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_signal("rssi"),
    ),
    RouterSensorDescription(
        key="sinr",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_signal("sinr"),
    ),
    RouterSensorDescription(
        key="signal_bars",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: integer(c.section("status").get("SignalIcon")),
        attrs_fn=lambda c: {"maksimum": integer(c.section("status").get("maxsignal"))},
    ),
    RouterSensorDescription(key="band", value_fn=_band),
    RouterSensorDescription(
        key="dl_bandwidth",
        native_unit_of_measurement=UnitOfFrequency.MEGAHERTZ,
        value_fn=_signal("dlbandwidth"),
    ),
    RouterSensorDescription(
        key="ul_bandwidth",
        native_unit_of_measurement=UnitOfFrequency.MEGAHERTZ,
        value_fn=_signal("ulbandwidth"),
    ),
    RouterSensorDescription(
        key="tx_power",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=DIAG,
        value_fn=lambda c: tx_power(c.section("signal").get("txpower")).get("PPusch"),
        attrs_fn=lambda c: tx_power(c.section("signal").get("txpower")),
    ),
    RouterSensorDescription(
        key="cqi",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=DIAG,
        value_fn=_signal("cqi0", integer),
        attrs_fn=lambda c: {"cqi1": integer(c.section("signal").get("cqi1"))},
    ),
    RouterSensorDescription(
        key="dl_mcs",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=DIAG,
        value_fn=lambda c: _first(mcs(c.section("signal").get("dl_mcs"))),
        attrs_fn=lambda c: mcs(c.section("signal").get("dl_mcs")),
    ),
    RouterSensorDescription(
        key="ul_mcs",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=DIAG,
        value_fn=lambda c: _first(mcs(c.section("signal").get("ul_mcs"))),
        attrs_fn=lambda c: mcs(c.section("signal").get("ul_mcs")),
    ),
    RouterSensorDescription(
        key="cell_id", entity_category=DIAG, value_fn=_text("signal", "cell_id")
    ),
    RouterSensorDescription(key="pci", entity_category=DIAG, value_fn=_text("signal", "pci")),
    RouterSensorDescription(
        key="enodeb_id", entity_category=DIAG, value_fn=_text("signal", "enodeb_id")
    ),
    RouterSensorDescription(key="tac", entity_category=DIAG, value_fn=_text("signal", "tac")),
    RouterSensorDescription(
        key="earfcn", entity_category=DIAG, value_fn=_text("signal", "earfcn")
    ),
    RouterSensorDescription(
        key="dl_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.MEGAHERTZ,
        entity_category=DIAG,
        value_fn=_signal("dlfrequency", frequency_mhz),
    ),
    RouterSensorDescription(
        key="ul_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        native_unit_of_measurement=UnitOfFrequency.MEGAHERTZ,
        entity_category=DIAG,
        value_fn=_signal("ulfrequency", frequency_mhz),
    ),
    RouterSensorDescription(
        key="transmission_mode", entity_category=DIAG, value_fn=_text("signal", "transmode")
    ),
    # --- sieć ---
    RouterSensorDescription(key="network_type", value_fn=_network_type),
    RouterSensorDescription(
        key="connection_status",
        device_class=SensorDeviceClass.ENUM,
        options=[*CONNECTION_STATUSES.values(), "other"],
        value_fn=_connection,
    ),
    RouterSensorDescription(key="operator", value_fn=_operator, attrs_fn=_operator_attrs),
    RouterSensorDescription(key="lte_bands", value_fn=_lte_bands, attrs_fn=_lte_bands_attrs),
    RouterSensorDescription(
        key="available_networks", value_fn=_networks, attrs_fn=_networks_attrs
    ),
    RouterSensorDescription(
        key="wan_ip", entity_category=DIAG, value_fn=_text("information", "WanIPAddress")
    ),
    # --- transfer ---
    RouterSensorDescription(
        key="download_rate",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.BYTES_PER_SECOND,
        suggested_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: number(c.section("traffic").get("CurrentDownloadRate")),
    ),
    RouterSensorDescription(
        key="upload_rate",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.BYTES_PER_SECOND,
        suggested_unit_of_measurement=UnitOfDataRate.MEGABITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda c: number(c.section("traffic").get("CurrentUploadRate")),
    ),
    RouterSensorDescription(
        key="total_download",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda c: number(c.section("traffic").get("TotalDownload")),
    ),
    RouterSensorDescription(
        key="total_upload",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIGABYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda c: number(c.section("traffic").get("TotalUpload")),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RouterConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(RouterSensor(coordinator, description) for description in SENSORS)


class RouterSensor(RouterEntity, SensorEntity):
    entity_description: RouterSensorDescription

    def __init__(self, coordinator: RouterCoordinator, description: RouterSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator)
