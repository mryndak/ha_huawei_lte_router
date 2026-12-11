"""Testy całej integracji na prawdziwym Home Assistancie z atrapą routera po HTTP."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util

from custom_components.huawei_lte_router.const import DOMAIN
from custom_components.huawei_lte_router.sensor import SENSORS

from .conftest import entity_id, setup_entry, state
from .fake_router import FakeRouter


async def _select(hass: HomeAssistant, key: str, option: str) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": entity_id(hass, "select", key), "option": option},
        blocking=True,
    )


async def _switch(hass: HomeAssistant, band: int, on: bool) -> None:
    await hass.services.async_call(
        "switch",
        "turn_on" if on else "turn_off",
        {"entity_id": entity_id(hass, "switch", f"lte_band_{band}")},
        blocking=True,
    )


async def _tick(hass: HomeAssistant, seconds: int = 31) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_signal_and_network_sensors(ha: HomeAssistant, router: FakeRouter) -> None:
    entry = await setup_entry(ha, router)
    assert entry.state is ConfigEntryState.LOADED

    for description in SENSORS:
        assert state(ha, "sensor", description.key).state != STATE_UNAVAILABLE

    assert float(state(ha, "sensor", "rsrp").state) == -94
    assert state(ha, "sensor", "rsrp").attributes["unit_of_measurement"] == "dBm"
    assert float(state(ha, "sensor", "rsrq").state) == -7
    assert float(state(ha, "sensor", "rssi").state) == -71
    assert float(state(ha, "sensor", "sinr").state) == 16
    assert state(ha, "sensor", "band").state == "B3 (1800 MHz)"
    assert float(state(ha, "sensor", "dl_bandwidth").state) == 15
    assert float(state(ha, "sensor", "dl_frequency").state) == 1872.5
    assert float(state(ha, "sensor", "tx_power").state) == 13
    assert state(ha, "sensor", "tx_power").attributes["PPucch"] == -1
    assert int(state(ha, "sensor", "cqi").state) == 15
    assert int(state(ha, "sensor", "dl_mcs").state) == 17
    assert state(ha, "sensor", "cell_id").state == "7692350"
    assert state(ha, "sensor", "enodeb_id").state == "0030048"
    assert state(ha, "sensor", "network_type").state == "LTE+"
    assert state(ha, "sensor", "connection_status").state == "connected"
    assert int(state(ha, "sensor", "signal_bars").state) == 5

    operator = state(ha, "sensor", "operator")
    assert operator.state == "PLAY"
    assert operator.attributes["kod_sieci"] == "26006"
    assert operator.attributes["technologia"] == "4G"
    assert operator.attributes["wybor_sieci"] == "automatyczny"

    bands = state(ha, "sensor", "lte_bands")
    assert bands.state == "B1+B3+B7+B20 (2100/1800/2600/800 MHz)"
    assert bands.attributes["obslugiwane"] == [1, 3, 7, 8, 20, 28, 32, 38, 41]

    # 9796 B/s -> Mbit/s (sugerowana jednostka)
    rate = state(ha, "sensor", "download_rate")
    assert rate.attributes["unit_of_measurement"] == "Mbit/s"
    assert float(rate.state) == pytest.approx(0.078368, abs=1e-3)

    assert state(ha, "binary_sensor", "carrier_aggregation").state == STATE_ON
    assert state(ha, "binary_sensor", "connected").state == STATE_ON
    assert state(ha, "binary_sensor", "roaming").state == STATE_OFF

    # przed wyszukaniem sieci liczba dostępnych sieci jest nieznana
    assert state(ha, "sensor", "available_networks").state == "unknown"


async def test_device_info(ha: HomeAssistant, router: FakeRouter) -> None:
    from homeassistant.helpers import device_registry as dr

    entry = await setup_entry(ha, router)
    devices = dr.async_entries_for_config_entry(dr.async_get(ha), entry.entry_id)
    assert len(devices) == 1
    device = devices[0]
    assert (DOMAIN, "TEST1234567890") in device.identifiers
    assert device.manufacturer == "Huawei"
    assert device.model == "HUAWEI 4G CPE Pro 2"
    assert device.model_id == "B628-265"
    assert device.sw_version == "10.0.5.1(H203SP1C983)"


async def test_band_preset_select(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    preset = state(ha, "select", "lte_band_preset")
    assert preset.state == "B1+B3+B7+B20 (2100/1800/2600/800 MHz)"
    assert preset.attributes["options"] == [
        "Wszystkie (auto)",
        "B1+B3+B7+B20 (2100/1800/2600/800 MHz)",
        "B1+B3+B7 (2100/1800/2600 MHz)",
        "B3+B7 (1800/2600 MHz)",
        "B1+B3 (2100/1800 MHz)",
        "B3 (1800 MHz)",
        "B7 (2600 MHz)",
        "B20 (800 MHz)",
    ]

    await _select(ha, "lte_band_preset", "B3+B7 (1800/2600 MHz)")
    assert router.state["net_mode"] == {
        "NetworkMode": "03",  # tryb sieci bez zmian
        "NetworkBand": "3FFFFFFF",
        "LTEBand": "44",
    }
    assert state(ha, "select", "lte_band_preset").state == "B3+B7 (1800/2600 MHz)"
    assert state(ha, "sensor", "lte_bands").state == "B3+B7 (1800/2600 MHz)"
    assert state(ha, "switch", "lte_band_20").state == STATE_OFF

    await _select(ha, "lte_band_preset", "Wszystkie (auto)")
    assert router.state["net_mode"]["LTEBand"] == "7FFFFFFFFFFFFFFF"
    assert state(ha, "select", "lte_band_preset").state == "Wszystkie (auto)"
    assert state(ha, "sensor", "lte_bands").state == "Wszystkie"
    assert state(ha, "switch", "lte_band_41").state == STATE_ON


async def test_custom_presets_from_options(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router, options={"scan_interval": 30, "presets": "3+7+20, 1+3"})
    assert state(ha, "select", "lte_band_preset").attributes["options"] == [
        "Wszystkie (auto)",
        "B3+B7+B20 (1800/2600/800 MHz)",
        "B1+B3 (2100/1800 MHz)",
        # obecne ustawienie routera spoza zestawów też jest na liście
        "B1+B3+B7+B20 (2100/1800/2600/800 MHz)",
    ]


async def test_band_switches(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    assert state(ha, "switch", "lte_band_3").state == STATE_ON
    assert state(ha, "switch", "lte_band_8").state == STATE_OFF
    # nazwa z częstotliwością, np. "Huawei B628-265 Band B3 (1800 MHz)"
    assert state(ha, "switch", "lte_band_3").name.endswith("B3 (1800 MHz)")
    assert state(ha, "switch", "lte_band_7").name.endswith("B7 (2600 MHz)")

    await _switch(ha, 8, True)
    assert router.state["net_mode"]["LTEBand"] == "800C5"
    assert state(ha, "sensor", "lte_bands").state == "B1+B3+B7+B8+B20 (2100/1800/2600/900/800 MHz)"

    await _switch(ha, 20, False)
    await _switch(ha, 8, False)
    await _switch(ha, 1, False)
    assert router.state["net_mode"]["LTEBand"] == "44"

    await _switch(ha, 7, False)
    assert router.state["net_mode"]["LTEBand"] == "4"
    # ostatniego pasma nie da się wyłączyć
    with pytest.raises(HomeAssistantError, match="co najmniej jedno pasmo"):
        await _switch(ha, 3, False)
    assert router.state["net_mode"]["LTEBand"] == "4"


async def test_switch_from_all_bands(ha: HomeAssistant, router: FakeRouter) -> None:
    """Wyłączenie pasma przy 'wszystkich' daje maskę obsługiwanych pasm bez niego."""
    router.state["net_mode"]["LTEBand"] = "7FFFFFFFFFFFFFFF"
    await setup_entry(ha, router)
    await _switch(ha, 41, False)
    # wszystkie pasma B628 (0x120880800C5) bez B41 (0x10000000000)
    assert router.state["net_mode"]["LTEBand"] == "20880800C5"
    # ponowne włączenie wszystkich wraca do maski "wszystkie"
    await _switch(ha, 41, True)
    assert router.state["net_mode"]["LTEBand"] == "7FFFFFFFFFFFFFFF"


async def test_set_lte_bands_service(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    await ha.services.async_call(DOMAIN, "set_lte_bands", {"bands": "1,3"}, blocking=True)
    assert router.state["net_mode"]["LTEBand"] == "5"

    await ha.services.async_call(
        DOMAIN, "set_lte_bands", {"bands": ["B3", 7, "20"]}, blocking=True
    )
    assert router.state["net_mode"]["LTEBand"] == "80044"

    with pytest.raises(ServiceValidationError):
        await ha.services.async_call(DOMAIN, "set_lte_bands", {"bands": "abc"}, blocking=True)
    with pytest.raises(HomeAssistantError, match="B2"):
        await ha.services.async_call(DOMAIN, "set_lte_bands", {"bands": "2+3"}, blocking=True)
    assert router.state["net_mode"]["LTEBand"] == "80044"


async def test_network_mode_select(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    mode = state(ha, "select", "network_mode")
    assert mode.state == "4g_only"
    assert mode.attributes["options"] == ["auto", "4g_only", "3g_only"]

    await _select(ha, "network_mode", "auto")
    # pasma LTE zostają bez zmian
    assert router.state["net_mode"] == {
        "NetworkMode": "00",
        "NetworkBand": "3FFFFFFF",
        "LTEBand": "80045",
    }
    assert state(ha, "select", "network_mode").state == "auto"


async def test_scan_and_manual_network(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    assert state(ha, "select", "network_selection").state == "auto"
    preferred = state(ha, "select", "preferred_network")
    assert preferred.state == "PLAY (26006) 4G"
    assert preferred.attributes["options"] == ["PLAY (26006) 4G"]

    result = await ha.services.async_call(
        DOMAIN, "scan_networks", {}, blocking=True, return_response=True
    )
    assert router.scans == 1
    assert [n["numeric"] for n in result["networks"]] == ["26006", "26003", "26001"]

    networks = state(ha, "sensor", "available_networks")
    assert networks.state == "3"
    assert networks.attributes["wyszukiwanie_trwa"] is False
    assert networks.attributes["ostatnie_wyszukiwanie"] is not None
    # sieć zabroniona (Plus) nie jest proponowana
    assert state(ha, "select", "preferred_network").attributes["options"] == [
        "PLAY (26006) 4G",
        "Orange (26003) 4G",
    ]

    await _select(ha, "preferred_network", "Orange (26003) 4G")
    assert router.state["register"] == {"Mode": "1", "Plmn": "26003", "Rat": "7"}
    assert state(ha, "select", "network_selection").state == "manual"
    assert state(ha, "select", "preferred_network").state == "Orange (26003) 4G"
    assert state(ha, "sensor", "operator").attributes["wybor_sieci"] == "ręczny"

    await _select(ha, "network_selection", "auto")
    assert router.state["register"] == {"Mode": "0", "Plmn": "", "Rat": ""}
    assert state(ha, "select", "network_selection").state == "auto"


async def test_manual_selection_keeps_current_network(
    ha: HomeAssistant, router: FakeRouter
) -> None:
    """Ręczny wybór bez wyszukiwania: router zostaje przy obecnej sieci."""
    await setup_entry(ha, router)
    await _select(ha, "network_selection", "manual")
    assert router.state["register"] == {"Mode": "1", "Plmn": "26006", "Rat": "7"}
    assert state(ha, "select", "preferred_network").state == "PLAY (26006) 4G"


async def test_scan_button_runs_in_background(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    await ha.services.async_call(
        "button",
        "press",
        {"entity_id": entity_id(ha, "button", "scan_networks")},
        blocking=True,
    )
    await ha.async_block_till_done(wait_background_tasks=True)
    assert router.scans == 1
    assert state(ha, "sensor", "available_networks").state == "3"


async def test_wifi_switches(ha: HomeAssistant, router: FakeRouter) -> None:
    """Wi-Fi: przełącznik wszystkich nadajników i osobne dla 2,4 / 5 GHz (atrapa)."""
    await setup_entry(ha, router)
    assert state(ha, "switch", "wifi").state == STATE_ON
    assert state(ha, "switch", "wifi_0").name.endswith("Wi-Fi 2,4 GHz")
    assert state(ha, "switch", "wifi_1").name.endswith("Wi-Fi 5 GHz")

    await ha.services.async_call(
        "switch", "turn_off", {"entity_id": entity_id(ha, "switch", "wifi_1")}, blocking=True
    )
    radios = {r["index"]: r["wifienable"] for r in router.state["wifi"]["radios"]["radio"]}
    assert radios == {"0": "1", "1": "0"}
    assert state(ha, "switch", "wifi_1").state == STATE_OFF
    # Wi-Fi jest włączone, dopóki działa którykolwiek nadajnik
    assert state(ha, "switch", "wifi").state == STATE_ON

    await ha.services.async_call(
        "switch", "turn_off", {"entity_id": entity_id(ha, "switch", "wifi")}, blocking=True
    )
    radios = {r["index"]: r["wifienable"] for r in router.state["wifi"]["radios"]["radio"]}
    assert radios == {"0": "0", "1": "0"}
    assert state(ha, "switch", "wifi").state == STATE_OFF

    await ha.services.async_call(
        "switch", "turn_on", {"entity_id": entity_id(ha, "switch", "wifi")}, blocking=True
    )
    radios = {r["index"]: r["wifienable"] for r in router.state["wifi"]["radios"]["radio"]}
    assert radios == {"0": "1", "1": "1"}
    # zapis zawiera pełną listę nadajników z identyfikatorami, bez nazw sieci i haseł
    endpoint, sent = router.writes[-1]
    assert endpoint == "wlan/status-switch-settings"
    assert {tuple(sorted(radio)) for radio in sent} == {("ID", "index", "wifienable")}


async def test_single_radio_has_one_wifi_switch(ha: HomeAssistant, router: FakeRouter) -> None:
    router.state["wifi"]["radios"]["radio"] = router.state["wifi"]["radios"]["radio"][:1]
    await setup_entry(ha, router)
    assert state(ha, "switch", "wifi").state == STATE_ON
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(ha)
    assert registry.async_get_entity_id("switch", DOMAIN, "TEST1234567890_wifi_0") is None


async def test_no_wifi_switch_when_unsupported(ha: HomeAssistant, router: FakeRouter) -> None:
    del router.state["wifi"]
    await setup_entry(ha, router)
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(ha)
    assert registry.async_get_entity_id("switch", DOMAIN, "TEST1234567890_wifi") is None


async def test_reboot_button(
    ha: HomeAssistant, router: FakeRouter, caplog: pytest.LogCaptureFixture
) -> None:
    """Restart (atrapa): polecenie device/control, potem ponowne logowanie."""
    await setup_entry(ha, router)
    assert router.logins == 1
    await ha.services.async_call(
        "button", "press", {"entity_id": entity_id(ha, "button", "reboot")}, blocking=True
    )
    assert router.reboots == 1
    assert ("device/control", {"Control": "1"}) in router.writes
    assert router.sessions == set()

    # po restarcie integracja loguje się od nowa przy kolejnym odczycie
    await _tick(ha)
    assert router.logins == 2
    assert float(state(ha, "sensor", "rsrp").state) == -94


async def test_scram_login(ha: HomeAssistant, router: FakeRouter) -> None:
    """B628 (emui webui 6.0) loguje się przez SCRAM, także z huawei-lte-api 1.11."""
    entry = await setup_entry(ha, router)
    assert entry.state is ConfigEntryState.LOADED
    assert router.logins == 1
    assert router.failed_logins == 0


async def test_legacy_sha256_login(ha: HomeAssistant, router: FakeRouter) -> None:
    """Starszy firmware bez SCRAM: logowanie SHA256 przez user/login."""
    router.scram = False
    entry = await setup_entry(ha, router)
    assert entry.state is ConfigEntryState.LOADED
    assert router.logins == 1
    assert float(state(ha, "sensor", "rsrp").state) == -94


async def test_relogin_after_session_expired(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    assert router.logins == 1

    router.expire_sessions()
    router.state["signal"]["rsrp"] = "-100dBm"
    await _tick(ha)

    assert router.logins == 2
    assert float(state(ha, "sensor", "rsrp").state) == -100


async def test_router_offline_and_back(
    ha: HomeAssistant, router: FakeRouter, caplog: pytest.LogCaptureFixture
) -> None:
    await setup_entry(ha, router)
    router.offline = True
    await _tick(ha)
    assert state(ha, "sensor", "rsrp").state == STATE_UNAVAILABLE
    assert state(ha, "select", "lte_band_preset").state == STATE_UNAVAILABLE
    # Home Assistant zapisuje w logu jeden błąd o niedostępnym routerze: tu jest oczekiwany
    assert "brak odpowiedzi routera" in caplog.text
    caplog.clear()

    router.offline = False
    await _tick(ha)
    assert float(state(ha, "sensor", "rsrp").state) == -94


async def test_wrong_password_starts_reauth(ha: HomeAssistant, router: FakeRouter) -> None:
    entry = await setup_entry(ha, router, password="zle")
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = ha.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


async def test_router_down_at_startup_retries(ha: HomeAssistant, router: FakeRouter) -> None:
    router.offline = True
    entry = await setup_entry(ha, router)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload_logs_out(ha: HomeAssistant, router: FakeRouter) -> None:
    entry = await setup_entry(ha, router)
    assert len(router.sessions) == 1
    assert await ha.config_entries.async_unload(entry.entry_id)
    await ha.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert router.sessions == set()
    assert state(ha, "sensor", "rsrp").state == STATE_UNAVAILABLE


async def test_options_change_reloads(ha: HomeAssistant, router: FakeRouter) -> None:
    entry = await setup_entry(ha, router)
    ha.config_entries.async_update_entry(entry, options={"scan_interval": 60, "presets": "3+7"})
    await ha.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.update_interval == timedelta(seconds=60)
    assert "B1+B3 (2100/1800 MHz)" not in state(ha, "select", "lte_band_preset").attributes["options"]
