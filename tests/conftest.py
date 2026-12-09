"""Wspólne elementy testów: prawdziwy Home Assistant i atrapa routera po HTTP."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.huawei_lte_router.const import DOMAIN

from .fake_router import PASSWORD, SERIAL, USERNAME, FakeRouter


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Pozwól Home Assistantowi ładować integrację z custom_components."""


@pytest.fixture(autouse=True)
def _no_integration_errors(caplog: pytest.LogCaptureFixture):
    """Każdy test pada, jeśli integracja zapisała błąd w logu."""
    yield
    errors = [
        record
        for record in caplog.get_records("call")
        if record.levelno >= logging.ERROR and "huawei_lte_router" in record.name
    ]
    assert not errors, [record.getMessage() for record in errors]


@pytest.fixture
def router(socket_enabled: None) -> FakeRouter:
    """Atrapa routera nasłuchująca na 127.0.0.1."""
    fake = FakeRouter()
    fake.start()
    yield fake
    fake.stop()


@pytest.fixture
async def ha(hass: HomeAssistant, router: FakeRouter) -> HomeAssistant:
    """Home Assistant; po teście integracja jest wyładowana, zanim zniknie router."""
    yield hass
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def entry_data(router: FakeRouter, **overrides: Any) -> dict[str, Any]:
    data = {CONF_URL: router.url, CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    data.update(overrides)
    return data


async def setup_entry(
    hass: HomeAssistant, router: FakeRouter, options: dict[str, Any] | None = None, **data: Any
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Huawei B628-265",
        unique_id=SERIAL,
        data=entry_data(router, **data),
        options=options or {},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def entity_id(hass: HomeAssistant, platform: str, key: str) -> str:
    result = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{SERIAL}_{key}")
    assert result is not None, f"brak encji {platform}.{key}"
    return result


def state(hass: HomeAssistant, platform: str, key: str):
    current = hass.states.get(entity_id(hass, platform, key))
    assert current is not None, f"encja {platform}.{key} nie ma stanu"
    return current
