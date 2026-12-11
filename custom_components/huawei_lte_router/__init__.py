"""Huawei LTE Router: sygnał, sieć operatora i blokada pasm LTE (agregacja)."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .api import RouterApi, RouterAuthError, RouterError
from .const import (
    ATTR_BAND,
    ATTR_BANDS,
    ATTR_CONFIG_ENTRY_ID,
    ATTR_TIMEOUT,
    DOMAIN,
    FORCE_MAX_TIMEOUT,
    FORCE_TIMEOUT,
    SERVICE_FORCE_PRIMARY_BAND,
    SERVICE_SCAN_NETWORKS,
    SERVICE_SET_LTE_BANDS,
)
from .coordinator import RouterConfigEntry, RouterCoordinator
from .helpers import parse_bands

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SET_BANDS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_BANDS): vol.Any(cv.string, [vol.Any(cv.string, vol.Coerce(int))]),
    }
)
SCAN_SCHEMA = vol.Schema({vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string})
FORCE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_BAND): vol.Any(cv.string, vol.Coerce(int)),
        vol.Optional(ATTR_BANDS): vol.Any(cv.string, [vol.Any(cv.string, vol.Coerce(int))]),
        vol.Optional(ATTR_TIMEOUT, default=FORCE_TIMEOUT): vol.All(
            vol.Coerce(int), vol.Range(min=10, max=FORCE_MAX_TIMEOUT)
        ),
    }
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Usługi integracji (wspólne dla wszystkich routerów)."""

    def coordinator_for(call: ServiceCall) -> RouterCoordinator:
        entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
        entries = [
            entry
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED
            and (entry_id is None or entry.entry_id == entry_id)
        ]
        if not entries:
            raise ServiceValidationError("Nie znaleziono działającego routera")
        if len(entries) > 1:
            raise ServiceValidationError(
                "Skonfigurowano kilka routerów: podaj config_entry_id"
            )
        return entries[0].runtime_data

    async def set_lte_bands(call: ServiceCall) -> None:
        try:
            bands = parse_bands(call.data[ATTR_BANDS])
        except ValueError as err:
            raise ServiceValidationError(f"Nieprawidłowa lista pasm: {err}") from err
        await coordinator_for(call).async_set_lte_bands(bands)

    async def scan_networks(call: ServiceCall) -> ServiceResponse:
        networks = await coordinator_for(call).async_scan_networks()
        return {"networks": networks}

    async def force_primary_band(call: ServiceCall) -> ServiceResponse:
        try:
            band = parse_bands(call.data[ATTR_BAND])
            bands = parse_bands(call.data[ATTR_BANDS]) if ATTR_BANDS in call.data else None
        except ValueError as err:
            raise ServiceValidationError(f"Nieprawidłowe pasmo: {err}") from err
        if len(band) != 1:
            raise ServiceValidationError("Podaj jedno pasmo główne, np. B7")
        return await coordinator_for(call).async_force_primary_band(
            band[0], bands, call.data[ATTR_TIMEOUT]
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_FORCE_PRIMARY_BAND,
        force_primary_band,
        schema=FORCE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_SET_LTE_BANDS, set_lte_bands, schema=SET_BANDS_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SCAN_NETWORKS,
        scan_networks,
        schema=SCAN_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: RouterConfigEntry) -> bool:
    api = RouterApi(
        entry.data[CONF_URL], entry.data[CONF_USERNAME], entry.data.get(CONF_PASSWORD, "")
    )
    try:
        static = await hass.async_add_executor_job(api.fetch_static)
    except RouterAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except RouterError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = RouterCoordinator(hass, entry, api, static)
    try:
        await coordinator.async_config_entry_first_refresh()
    except BaseException:
        await hass.async_add_executor_job(api.close)
        raise
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RouterConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await hass.async_add_executor_job(entry.runtime_data.api.close)
    return unloaded


async def _async_reload(hass: HomeAssistant, entry: RouterConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
