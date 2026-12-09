"""Koordynator: cykliczne odczyty routera i zmiany ustawień sieci."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import RouterApi, RouterAuthError, RouterError
from .const import (
    CONF_PRESETS,
    CONF_SCAN_INTERVAL,
    DEFAULT_PRESETS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MANUFACTURER,
)
from .helpers import (
    LTE_ALL,
    available_modes,
    band_bit,
    bands_to_mask,
    effective_bands,
    parse_mask,
    parse_plmn_list,
    parse_presets,
    supported_bands,
    wifi_radios,
)

_LOGGER = logging.getLogger(__name__)

type RouterConfigEntry = ConfigEntry[RouterCoordinator]


class RouterCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Stan routera odczytywany co `scan_interval` sekund."""

    config_entry: RouterConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: RouterConfigEntry,
        api: RouterApi,
        static: dict[str, Any],
    ) -> None:
        interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
        )
        self.api = api
        self.static = static
        self.supported_bands = supported_bands(static.get("mode_list"))
        self.network_modes = available_modes(static.get("mode_list"))
        try:
            self.presets = parse_presets(entry.options.get(CONF_PRESETS, DEFAULT_PRESETS))
        except ValueError:
            _LOGGER.warning("Nieprawidłowe zestawy pasm w opcjach, używam domyślnych")
            self.presets = parse_presets(DEFAULT_PRESETS)
        # Wynik ostatniego skanowania sieci (None: jeszcze nie skanowano)
        self.networks: list[dict[str, str]] | None = None
        self.last_scan: Any = None
        self.scanning = False

    # --- odczyty -----------------------------------------------------------------

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            return await self.hass.async_add_executor_job(self.api.poll)
        except RouterAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except RouterError as err:
            raise UpdateFailed(str(err)) from err

    def section(self, key: str) -> dict[str, Any]:
        data = (self.data or {}).get(key)
        return data if isinstance(data, dict) else {}

    @property
    def lte_mask(self) -> int | None:
        return parse_mask(self.section("net_mode").get("LTEBand"))

    @property
    def enabled_bands(self) -> list[int]:
        return effective_bands(self.lte_mask, self.supported_bands)

    @property
    def device_info(self) -> DeviceInfo:
        info = self.static.get("information") or {}
        basic = self.static.get("basic_information") or {}
        model = info.get("DeviceName") or basic.get("devicename") or "LTE"
        return DeviceInfo(
            identifiers={(DOMAIN, self.unique_id)},
            manufacturer=MANUFACTURER,
            model=basic.get("spreadname_en") or model,
            model_id=model,
            name=f"{MANUFACTURER} {model}",
            sw_version=info.get("SoftwareVersion"),
            hw_version=info.get("HardwareVersion"),
            configuration_url=self.api.url,
        )

    @property
    def unique_id(self) -> str:
        return self.config_entry.unique_id or self.config_entry.entry_id

    # --- zmiany ------------------------------------------------------------------

    async def _write(self, func, *args, **kwargs) -> None:
        try:
            await self.hass.async_add_executor_job(lambda: func(*args, **kwargs))
        except RouterError as err:
            raise HomeAssistantError(f"Router odrzucił zmianę: {err}") from err
        await self.async_refresh()

    async def async_set_lte_mask(self, mask: int) -> None:
        """Ustaw pasma LTE (maska bitowa). Pusta maska jest odrzucana."""
        if mask != LTE_ALL:
            unsupported = [
                bit + 1
                for bit in range(64)
                if mask & (1 << bit) and bit + 1 not in self.supported_bands
            ]
            if unsupported:
                raise HomeAssistantError(
                    f"Router nie obsługuje pasm: {', '.join(f'B{b}' for b in unsupported)}"
                )
            if mask == 0:
                raise HomeAssistantError("Musi zostać włączone co najmniej jedno pasmo LTE")
        await self._write(self.api.set_net_mode, lte_mask=mask)

    async def async_set_lte_bands(self, bands: list[int]) -> None:
        await self.async_set_lte_mask(bands_to_mask(bands))

    async def async_toggle_band(self, band: int, enabled: bool) -> None:
        current = self.lte_mask
        if current is None or current == LTE_ALL:
            current = bands_to_mask(self.supported_bands)
        # pasma nieobsługiwane przez router nie trafiają do nowej maski
        current &= bands_to_mask(self.supported_bands)
        mask = current | band_bit(band) if enabled else current & ~band_bit(band)
        if mask == bands_to_mask(self.supported_bands):
            mask = LTE_ALL
        await self.async_set_lte_mask(mask)

    async def async_set_network_mode(self, code: str) -> None:
        if code not in self.network_modes:
            raise HomeAssistantError(f"Router nie obsługuje trybu sieci {code}")
        await self._write(self.api.set_net_mode, network_mode=code)

    async def async_set_auto_selection(self) -> None:
        await self._write(self.api.set_register, "0", "", "")

    async def async_set_manual_network(self, numeric: str, rat: str) -> None:
        await self._write(self.api.set_register, "1", numeric, rat)

    @property
    def wifi_radio_indexes(self) -> list[str]:
        """Indeksy nadajników Wi-Fi wykryte przy starcie (puste: brak obsługi)."""
        return [str(radio["index"]) for radio in wifi_radios(self.static.get("wifi"))]

    def wifi_enabled(self, index: str | None = None) -> bool | None:
        radios = wifi_radios(self.section("wifi"))
        if index is not None:
            radios = [radio for radio in radios if str(radio.get("index")) == index]
        if not radios:
            return None
        return any(str(radio.get("wifienable")) == "1" for radio in radios)

    async def async_set_wifi(self, enabled: bool, index: str | None = None) -> None:
        await self._write(self.api.set_wifi, enabled, index)

    async def async_reboot(self) -> None:
        """Uruchom router ponownie; encje będą niedostępne, dopóki nie wróci."""
        try:
            await self.hass.async_add_executor_job(self.api.reboot)
        except RouterError as err:
            raise HomeAssistantError(f"Router odrzucił restart: {err}") from err

    async def async_scan_networks(self) -> list[dict[str, str]]:
        """Wyszukaj sieci operatorów (do kilku minut, internet zostanie przerwany)."""
        if self.scanning:
            raise HomeAssistantError("Wyszukiwanie sieci już trwa")
        self.scanning = True
        self.async_update_listeners()
        try:
            response = await self.hass.async_add_executor_job(self.api.scan_networks)
        except RouterError as err:
            raise HomeAssistantError(f"Wyszukiwanie sieci nie powiodło się: {err}") from err
        finally:
            self.scanning = False
            self.async_update_listeners()
        self.networks = parse_plmn_list(response)
        self.last_scan = dt_util.utcnow()
        await self.async_refresh()
        return self.networks
