"""Listy wyboru: zestaw pasm LTE, tryb sieci, wybór sieci operatora."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .coordinator import RouterConfigEntry, RouterCoordinator
from .entity import RouterEntity
from .helpers import (
    NETWORK_MODES,
    band_name,
    current_preset,
    option_to_mask,
    plmn_option,
    preset_options,
)

SELECTION_AUTO = "auto"
SELECTION_MANUAL = "manual"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RouterConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            LteBandPresetSelect(coordinator),
            NetworkModeSelect(coordinator),
            NetworkSelectionSelect(coordinator),
            PreferredNetworkSelect(coordinator),
            PreferredPrimaryBandSelect(coordinator),
        ]
    )


class LteBandPresetSelect(RouterEntity, SelectEntity):
    """Zestaw włączonych pasm LTE (blokada pasm, od której zależy agregacja)."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RouterCoordinator) -> None:
        super().__init__(coordinator, "lte_band_preset")

    @property
    def current_option(self) -> str | None:
        return current_preset(self.coordinator.lte_mask, self.coordinator.supported_bands)

    @property
    def options(self) -> list[str]:
        options = preset_options(self.coordinator.presets, self.coordinator.supported_bands)
        current = self.current_option
        # pasma ustawione inaczej niż w zestawach (np. przełącznikami) też są pokazane
        if current is not None and current not in options:
            options.append(current)
        return options

    async def async_select_option(self, option: str) -> None:
        try:
            mask = option_to_mask(option)
        except ValueError as err:
            raise HomeAssistantError(f"Nieznany zestaw pasm: {option}") from err
        await self.coordinator.async_set_lte_mask(mask)


class NetworkModeSelect(RouterEntity, SelectEntity):
    """Tryb sieci: auto / tylko 4G / 4G+3G ..."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RouterCoordinator) -> None:
        super().__init__(coordinator, "network_mode")
        self._attr_options = [NETWORK_MODES[code] for code in coordinator.network_modes]

    @property
    def current_option(self) -> str | None:
        code = self.coordinator.section("net_mode").get("NetworkMode")
        option = NETWORK_MODES.get(str(code)) if code is not None else None
        return option if option in self.options else None

    async def async_select_option(self, option: str) -> None:
        codes = {name: code for code, name in NETWORK_MODES.items()}
        await self.coordinator.async_set_network_mode(codes[option])


def _current_network(coordinator: RouterCoordinator) -> tuple[str, str, str] | None:
    """(etykieta, kod PLMN, RAT) sieci, w której router jest teraz zarejestrowany."""
    plmn = coordinator.section("plmn")
    numeric = str(plmn.get("Numeric") or "").strip()
    if not numeric:
        return None
    rat = str(plmn.get("Rat") or "").strip()
    name = (plmn.get("ShortName") or plmn.get("FullName") or "").strip()
    return plmn_option(name, numeric, rat), numeric, rat


class NetworkSelectionSelect(RouterEntity, SelectEntity):
    """Wyszukiwanie sieci: automatyczne albo ręczne (stała sieć operatora)."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [SELECTION_AUTO, SELECTION_MANUAL]

    def __init__(self, coordinator: RouterCoordinator) -> None:
        super().__init__(coordinator, "network_selection")

    @property
    def current_option(self) -> str | None:
        mode = self.coordinator.section("register").get("Mode")
        if mode in (None, ""):
            return None
        return SELECTION_MANUAL if str(mode) == "1" else SELECTION_AUTO

    async def async_select_option(self, option: str) -> None:
        if option == SELECTION_AUTO:
            await self.coordinator.async_set_auto_selection()
            return
        # ręczny wybór bez wskazania sieci: zostań przy obecnej
        current = _current_network(self.coordinator)
        if current is None:
            raise HomeAssistantError(
                "Router nie jest zarejestrowany w żadnej sieci; wybierz sieć na liście"
                " preferowanych sieci (najpierw wyszukaj sieci)"
            )
        _, numeric, rat = current
        await self.coordinator.async_set_manual_network(numeric, rat)


class PreferredNetworkSelect(RouterEntity, SelectEntity):
    """Sieć operatora wybrana ręcznie; lista pochodzi z wyszukiwania sieci."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RouterCoordinator) -> None:
        super().__init__(coordinator, "preferred_network")

    def _choices(self) -> dict[str, tuple[str, str]]:
        choices: dict[str, tuple[str, str]] = {}
        for network in self.coordinator.networks or []:
            if network["state"] != "forbidden":
                choices[network["label"]] = (network["numeric"], network["rat"])
        current = _current_network(self.coordinator)
        if current is not None:
            choices.setdefault(current[0], (current[1], current[2]))
        selected = self._registered()
        if selected is not None:
            choices.setdefault(selected[0], (selected[1], selected[2]))
        return choices

    def _registered(self) -> tuple[str, str, str] | None:
        """Sieć ustawiona ręcznie w routerze (gdy wybór jest ręczny)."""
        register = self.coordinator.section("register")
        numeric = str(register.get("Plmn") or "").strip()
        if str(register.get("Mode")) != "1" or not numeric:
            return None
        rat = str(register.get("Rat") or "").strip()
        for network in self.coordinator.networks or []:
            if network["numeric"] == numeric and (not rat or network["rat"] == rat):
                return network["label"], numeric, network["rat"]
        current = _current_network(self.coordinator)
        if current is not None and current[1] == numeric:
            return current
        return plmn_option("", numeric, rat), numeric, rat

    @property
    def options(self) -> list[str]:
        return list(self._choices())

    @property
    def current_option(self) -> str | None:
        selected = self._registered()
        if selected is not None:
            return selected[0]
        current = _current_network(self.coordinator)
        return current[0] if current else None

    async def async_select_option(self, option: str) -> None:
        choices = self._choices()
        if option not in choices:
            raise HomeAssistantError(f"Nieznana sieć: {option}")
        numeric, rat = choices[option]
        await self.coordinator.async_set_manual_network(numeric, rat)


class PreferredPrimaryBandSelect(RouterEntity, SelectEntity, RestoreEntity):
    """Pasmo, które przycisk "Wymuś pasmo główne" ustawia jako główne.

    Sam wybór niczego w routerze nie zmienia; wartość jest pamiętana w Home Assistancie.
    """

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: RouterCoordinator) -> None:
        super().__init__(coordinator, "preferred_primary_band")
        self._bands = {band_name(band): band for band in coordinator.supported_bands}
        self._attr_options = list(self._bands)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in self._bands:
            self.coordinator.preferred_primary_band = self._bands[last.state]
            # przycisk mógł zostać dodany wcześniej: odśwież jego dostępność
            self.coordinator.async_update_listeners()

    @property
    def current_option(self) -> str | None:
        band = self.coordinator.preferred_primary_band
        return band_name(band) if band is not None else None

    async def async_select_option(self, option: str) -> None:
        if option not in self._bands:
            raise HomeAssistantError(f"Nieznane pasmo: {option}")
        self.coordinator.preferred_primary_band = self._bands[option]
        self.coordinator.async_update_listeners()
