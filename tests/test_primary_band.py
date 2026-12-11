"""Wymuszanie pasma głównego (PCC) na atrapie routera."""

from __future__ import annotations

import asyncio

import pytest
from pytest_homeassistant_custom_component.common import mock_restore_cache

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.huawei_lte_router import const
from custom_components.huawei_lte_router.const import DOMAIN

from .conftest import entity_id, setup_entry, state
from .fake_router import FakeRouter

# Atrapa startuje z pasmami B1+B3+B7+B20 (maska 80045) i pasmem głównym B3.
START_MASK = "80045"


@pytest.fixture(autouse=True)
def _fast(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bez prawdziwych odstępów czasu między krokami."""
    monkeypatch.setattr(const, "FORCE_POLL_INTERVAL", 0.01)
    monkeypatch.setattr(const, "FORCE_SETTLE", 0)
    monkeypatch.setattr(const, "FORCE_VERIFY", 0.05)


def _masks(router: FakeRouter) -> list[str]:
    return [body["LTEBand"] for endpoint, body in router.writes if endpoint == "net/net-mode"]


async def _force(hass: HomeAssistant, **data) -> dict:
    return await hass.services.async_call(
        DOMAIN, "force_primary_band", data, blocking=True, return_response=True
    )


async def test_force_with_band_set(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    assert state(ha, "sensor", "band").state == "B3 (1800 MHz)"

    result = await _force(ha, band="B7", bands="B1+B7")

    assert result["success"] is True
    assert result["changed"] is True
    assert result["primary_band"] == "B7"
    assert result["bands"] == "B1+B7"
    # najpierw samo B7, potem zestaw z B1 jako pasmem dodatkowym
    assert _masks(router) == ["40", "41"]
    assert router.state["signal"]["band"] == "7"
    await ha.async_block_till_done()
    assert state(ha, "sensor", "band").state == "B7 (2600 MHz)"


async def test_force_keeps_current_band_set(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    result = await _force(ha, band=7)
    assert result["success"] is True
    assert _masks(router) == ["40", START_MASK]
    assert router.state["net_mode"]["LTEBand"] == START_MASK


async def test_already_primary_changes_nothing(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    result = await _force(ha, band="B3")
    assert result == result | {"success": True, "changed": False, "primary_band": "B3"}
    assert _masks(router) == []


async def test_network_moves_connection_back(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    router.reattach_on_change = True
    result = await _force(ha, band="B7", bands="B1+B7")
    assert result["success"] is False
    assert result["changed"] is True
    assert result["primary_band"] == "B1"
    assert router.state["net_mode"]["LTEBand"] == "41"


async def test_no_coverage_restores_bands(ha: HomeAssistant, router: FakeRouter) -> None:
    entry = await setup_entry(ha, router)
    router.no_coverage = {7}
    with pytest.raises(HomeAssistantError, match="B7"):
        await entry.runtime_data.async_force_primary_band(7, [1, 7], timeout=0.2)
    assert _masks(router) == ["40", "41"]
    assert router.state["signal"]["band"] == "1"
    assert entry.runtime_data.forcing is False


async def test_cancel_restores_bands(ha: HomeAssistant, router: FakeRouter) -> None:
    """Przerwanie (np. zatrzymanie Home Assistanta) nie zostawia jednego pasma."""
    entry = await setup_entry(ha, router)
    router.no_coverage = {7}
    task = asyncio.create_task(entry.runtime_data.async_force_primary_band(7, timeout=60))
    for _ in range(100):
        await asyncio.sleep(0.01)
        if router.state["net_mode"]["LTEBand"] == "40":
            break
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert router.state["net_mode"]["LTEBand"] == START_MASK
    assert entry.runtime_data.forcing is False


async def test_invalid_requests(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    with pytest.raises(HomeAssistantError, match="musi być w zestawie"):
        await _force(ha, band="B7", bands="B1+B3")
    with pytest.raises(HomeAssistantError, match="B2"):
        await _force(ha, band="B2")
    with pytest.raises(HomeAssistantError, match="B2"):
        await _force(ha, band="B7", bands="B2+B7")
    with pytest.raises(ServiceValidationError):
        await _force(ha, band="B1+B7")
    with pytest.raises(ServiceValidationError):
        await _force(ha, band="abc")
    assert _masks(router) == []


async def test_second_call_while_forcing(ha: HomeAssistant, router: FakeRouter) -> None:
    entry = await setup_entry(ha, router)
    coordinator = entry.runtime_data
    router.no_coverage = {7}
    task = asyncio.create_task(coordinator.async_force_primary_band(7, timeout=0.3))
    await asyncio.sleep(0)
    assert coordinator.forcing is True
    with pytest.raises(HomeAssistantError, match="już trwa"):
        await coordinator.async_force_primary_band(1)
    with pytest.raises(HomeAssistantError):
        await task


async def test_select_and_button(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    button = entity_id(ha, "button", "force_primary_band")
    # bez wybranego pasma przycisk jest niedostępny
    assert ha.states.get(button).state == STATE_UNAVAILABLE
    assert "B7 (2600 MHz)" in state(ha, "select", "preferred_primary_band").attributes["options"]

    await ha.services.async_call(
        "select",
        "select_option",
        {"entity_id": entity_id(ha, "select", "preferred_primary_band"), "option": "B7 (2600 MHz)"},
        blocking=True,
    )
    assert _masks(router) == []  # sam wybór nie zmienia routera
    assert ha.states.get(button).state != STATE_UNAVAILABLE

    await ha.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    await ha.async_block_till_done(wait_background_tasks=True)
    assert _masks(router) == ["40", START_MASK]
    assert router.state["signal"]["band"] == "7"
    assert state(ha, "sensor", "band").state == "B7 (2600 MHz)"


async def test_preferred_band_is_restored(ha: HomeAssistant, router: FakeRouter) -> None:
    """Wybór pasma przetrwa ponowne uruchomienie Home Assistanta."""
    entry = await setup_entry(ha, router)
    select = entity_id(ha, "select", "preferred_primary_band")
    assert await ha.config_entries.async_unload(entry.entry_id)

    mock_restore_cache(ha, [State(select, "B7 (2600 MHz)")])
    assert await ha.config_entries.async_setup(entry.entry_id)
    await ha.async_block_till_done()

    assert ha.states.get(select).state == "B7 (2600 MHz)"
    assert entry.runtime_data.preferred_primary_band == 7
    assert ha.states.get(entity_id(ha, "button", "force_primary_band")).state != STATE_UNAVAILABLE
