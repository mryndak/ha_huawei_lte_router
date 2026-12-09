"""Konfiguracja przez interfejs: adres routera, logowanie i opcje."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD, CONF_URL, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .api import RouterApi, RouterAuthError, RouterError
from .const import (
    CONF_PRESETS,
    CONF_SCAN_INTERVAL,
    DEFAULT_PRESETS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_URL,
    DEFAULT_USERNAME,
    DOMAIN,
    MANUFACTURER,
    MIN_SCAN_INTERVAL,
)
from .helpers import parse_presets

_LOGGER = logging.getLogger(__name__)


def _normalize_url(url: str) -> str:
    url = url.strip()
    if "://" not in url:
        url = f"http://{url}"
    if not url.endswith("/"):
        url += "/"
    return url


def _check_router(url: str, username: str, password: str) -> dict[str, Any]:
    """Zaloguj się, odczytaj dane urządzenia i wyloguj (w executorze)."""
    api = RouterApi(url, username, password)
    try:
        return api.fetch_static()
    finally:
        api.close()


class HuaweiLteRouterConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HuaweiLteRouterOptionsFlow()

    async def _validate(self, data: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str]]:
        try:
            static = await self.hass.async_add_executor_job(
                _check_router, data[CONF_URL], data[CONF_USERNAME], data.get(CONF_PASSWORD, "")
            )
        except RouterAuthError:
            return None, {"base": "invalid_auth"}
        except RouterError:
            _LOGGER.debug("Router niedostępny", exc_info=True)
            return None, {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Nieoczekiwany błąd przy łączeniu z routerem")
            return None, {"base": "unknown"}
        return static, {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_URL] = _normalize_url(user_input[CONF_URL])
            static, errors = await self._validate(user_input)
            if static is not None:
                info = static.get("information") or {}
                await self.async_set_unique_id(info.get("SerialNumber") or user_input[CONF_URL])
                self._abort_if_unique_id_configured(updates={CONF_URL: user_input[CONF_URL]})
                model = info.get("DeviceName") or (static.get("basic_information") or {}).get(
                    "devicename"
                )
                title = f"{MANUFACTURER} {model}" if model else f"{MANUFACTURER} LTE"
                return self.async_create_entry(title=title, data=user_input)

        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_URL, default=defaults.get(CONF_URL, DEFAULT_URL)): str,
                vol.Required(
                    CONF_USERNAME, default=defaults.get(CONF_USERNAME, DEFAULT_USERNAME)
                ): str,
                vol.Optional(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            static, errors = await self._validate(data)
            if static is not None:
                return self.async_update_reload_and_abort(entry, data=data)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_USERNAME, default=entry.data.get(CONF_USERNAME, DEFAULT_USERNAME)
                ): str,
                vol.Optional(CONF_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
            description_placeholders={"url": entry.data[CONF_URL]},
        )


class HuaweiLteRouterOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                parse_presets(user_input.get(CONF_PRESETS, ""))
            except ValueError:
                errors[CONF_PRESETS] = "invalid_presets"
            else:
                return self.async_create_entry(data=user_input)

        options = user_input or self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): vol.All(vol.Coerce(int), vol.Range(min=MIN_SCAN_INTERVAL, max=3600)),
                vol.Optional(
                    CONF_PRESETS, default=options.get(CONF_PRESETS, DEFAULT_PRESETS)
                ): str,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
