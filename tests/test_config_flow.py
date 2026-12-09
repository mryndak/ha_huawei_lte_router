"""Testy konfiguracji przez interfejs."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.huawei_lte_router.const import DOMAIN

from .conftest import setup_entry
from .fake_router import PASSWORD, SERIAL, FakeRouter


async def _start(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def test_user_flow_creates_entry(ha: HomeAssistant, router: FakeRouter) -> None:
    result = await _start(ha)
    # adres bez schematu i ukośnika też jest przyjmowany
    url = router.url.removeprefix("http://").rstrip("/")
    result = await ha.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: url, CONF_USERNAME: "admin", CONF_PASSWORD: PASSWORD}
    )
    await ha.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Huawei B628-265"
    assert result["data"][CONF_URL] == router.url
    assert result["result"].unique_id == SERIAL
    # sprawdzenie routera wylogowuje się po sobie; zostaje tylko sesja integracji
    assert len(router.sessions) == 1


async def test_user_flow_invalid_auth(ha: HomeAssistant, router: FakeRouter) -> None:
    result = await _start(ha)
    result = await ha.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: router.url, CONF_USERNAME: "admin", CONF_PASSWORD: "zle"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    assert router.failed_logins == 1


async def test_user_flow_cannot_connect(ha: HomeAssistant, router: FakeRouter) -> None:
    router.offline = True
    result = await _start(ha)
    result = await ha.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: router.url, CONF_USERNAME: "admin", CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_already_configured(ha: HomeAssistant, router: FakeRouter) -> None:
    await setup_entry(ha, router)
    result = await _start(ha)
    result = await ha.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: router.url, CONF_USERNAME: "admin", CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_flow(ha: HomeAssistant, router: FakeRouter) -> None:
    entry = await setup_entry(ha, router, password="stare")
    flow = ha.config_entries.flow.async_progress_by_handler(DOMAIN)[0]

    result = await ha.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_USERNAME: "admin", CONF_PASSWORD: "dalej-zle"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    result = await ha.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_USERNAME: "admin", CONF_PASSWORD: PASSWORD}
    )
    await ha.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == PASSWORD
    assert entry.runtime_data is not None


async def test_options_flow(ha: HomeAssistant, router: FakeRouter) -> None:
    entry = await setup_entry(ha, router)
    result = await ha.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    result = await ha.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 20, "presets": "1+3, B9x"}
    )
    assert result["errors"] == {"presets": "invalid_presets"}

    result = await ha.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 20, "presets": "1+3, 3+7"}
    )
    await ha.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"scan_interval": 20, "presets": "1+3, 3+7"}
