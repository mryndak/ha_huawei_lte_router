"""Komunikacja z routerem przez bibliotekę huawei-lte-api (synchronicznie).

Wszystkie metody blokują wątek: Home Assistant woła je w executorze.
Dostęp do jednej sesji routera jest szeregowany blokadą.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
import threading
from typing import Any, TypeVar

from huawei_lte_api.api.User import User
from huawei_lte_api.Client import Client
from huawei_lte_api.exceptions import (
    ResponseErrorException,
    ResponseErrorLoginCsrfException,
    ResponseErrorLoginRequiredException,
    ResponseErrorNotSupportedException,
    ResponseErrorWrongSessionToken,
)
from huawei_lte_api.Session import Session
import requests

from .const import REQUEST_TIMEOUT, SCAN_TIMEOUT
from .helpers import NETWORK_BAND_ALL, format_mask, wifi_radios
from .login import login

_LOGGER = logging.getLogger(__name__)
T = TypeVar("T")

# Kody błędów logowania: zły użytkownik / hasło, oraz blokada po zbyt wielu próbach
_AUTH_ERROR_CODES = {108001, 108002, 108006}
_LOCKED_ERROR_CODE = 108007


def _close_quietly(session: Session | None) -> None:
    if session is None:
        return
    try:
        session.close()
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Błąd przy zamykaniu sesji", exc_info=True)

# Błędy, po których wystarczy zalogować się od nowa
_SESSION_ERRORS = (
    ResponseErrorLoginRequiredException,
    ResponseErrorWrongSessionToken,
    ResponseErrorLoginCsrfException,
)

# Odczyty wykonywane przy każdym odświeżeniu: klucz -> (grupa API, metoda)
POLL_ENDPOINTS: dict[str, tuple[str, str]] = {
    "signal": ("device", "signal"),
    "status": ("monitoring", "status"),
    "traffic": ("monitoring", "traffic_statistics"),
    "plmn": ("net", "current_plmn"),
    "net_mode": ("net", "net_mode"),
    "register": ("net", "register"),
    "information": ("device", "information"),
    "wifi": ("wlan", "status_switch_settings"),
}


class RouterError(Exception):
    """Błąd routera lub połączenia."""


class RouterAuthError(RouterError):
    """Złe dane logowania albo konto zablokowane po zbyt wielu próbach."""


class RouterConnectionError(RouterError):
    """Router nie odpowiada."""


class RouterApi:
    """Jedna zalogowana sesja w routerze."""

    def __init__(self, url: str, username: str, password: str) -> None:
        self.url = url
        self._username = username
        self._password = password
        self._connection: Session | None = None
        self._user: User | None = None
        self._client: Client | None = None
        self._lock = threading.RLock()

    # --- sesja -----------------------------------------------------------------

    def _connect(self) -> Client:
        if self._client is not None:
            return self._client
        session: Session | None = None
        try:
            session = Session(self.url, timeout=REQUEST_TIMEOUT)
            user = login(session, self._username, self._password)
        except requests.exceptions.RequestException as err:
            _close_quietly(session)
            raise RouterConnectionError(f"brak połączenia z {self.url}: {err}") from err
        except ResponseErrorException as err:
            _close_quietly(session)
            if err.code in _AUTH_ERROR_CODES:
                raise RouterAuthError("nieprawidłowy login lub hasło") from err
            if err.code == _LOCKED_ERROR_CODE:
                raise RouterAuthError(
                    "zbyt wiele nieudanych logowań, router tymczasowo blokuje konto"
                ) from err
            raise RouterError(f"router odrzucił logowanie: {err}") from err
        self._connection, self._user = session, user
        self._client = Client(session)
        return self._client

    def _drop(self, logout: bool = False) -> None:
        session, user = self._connection, self._user
        self._connection, self._user, self._client = None, None, None
        if session is None:
            return
        if logout and user is not None and self._password:
            try:
                user.logout()
            except Exception:  # noqa: BLE001 - wylogowanie nie może przerwać pracy
                _LOGGER.debug("Błąd przy wylogowaniu", exc_info=True)
        _close_quietly(session)

    def close(self) -> None:
        """Wyloguj się z routera."""
        with self._lock:
            self._drop(logout=True)

    def _call(self, func: Callable[[Client], T]) -> T:
        """Wywołaj operację; po wygaśnięciu sesji zaloguj się ponownie raz."""
        with self._lock:
            for attempt in (1, 2):
                client = self._connect()
                try:
                    return func(client)
                except _SESSION_ERRORS:
                    _LOGGER.debug("Sesja routera wygasła, loguję ponownie")
                    self._drop()
                    if attempt == 2:
                        raise RouterAuthError("router nie przyjmuje sesji po zalogowaniu") from None
                except requests.exceptions.RequestException as err:
                    self._drop()
                    raise RouterConnectionError(f"brak odpowiedzi routera: {err}") from err
                except ResponseErrorException as err:
                    raise RouterError(f"router zwrócił błąd: {err}") from err
            raise RouterError("nieosiągalne")  # pragma: no cover

    # --- odczyty -----------------------------------------------------------------

    def fetch_static(self) -> dict[str, Any]:
        """Dane stałe: informacje o urządzeniu i obsługiwane tryby oraz pasma."""

        def read(client: Client) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, getter in (
                ("information", client.device.information),
                ("basic_information", client.device.basic_information),
                ("mode_list", client.net.net_mode_list),
                ("wifi", client.wlan.status_switch_settings),
            ):
                try:
                    result[key] = getter() or {}
                except ResponseErrorNotSupportedException:
                    result[key] = {}
            return result

        return self._call(read)

    def poll(self) -> dict[str, Any]:
        """Bieżący stan routera. Nieobsługiwane odczyty dają pusty słownik."""

        def read(client: Client) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, (group, method) in POLL_ENDPOINTS.items():
                try:
                    result[key] = getattr(getattr(client, group), method)() or {}
                except ResponseErrorNotSupportedException:
                    result[key] = {}
            return result

        return self._call(read)

    def scan_networks(self) -> dict[str, Any]:
        """Wyszukaj dostępne sieci operatorów. Trwa długo i rozłącza internet."""

        def scan(client: Client) -> dict[str, Any]:
            assert self._connection is not None
            self._connection.timeout = SCAN_TIMEOUT
            try:
                return client.net.plmn_list() or {}
            finally:
                if self._connection is not None:
                    self._connection.timeout = REQUEST_TIMEOUT

        return self._call(scan)

    # --- zmiany ------------------------------------------------------------------

    def set_net_mode(self, *, network_mode: str | None = None, lte_mask: int | None = None) -> None:
        """Zmień tryb sieci i/lub pasma LTE, zachowując pozostałe ustawienia."""

        def write(client: Client) -> None:
            current = client.net.net_mode() or {}
            mode = network_mode if network_mode is not None else current.get("NetworkMode") or "00"
            lte = format_mask(lte_mask) if lte_mask is not None else current.get("LTEBand")
            band = current.get("NetworkBand") or NETWORK_BAND_ALL
            _LOGGER.info("Ustawiam tryb sieci %s, pasma LTE 0x%s", mode, lte)
            client.net.set_net_mode(lteband=lte, networkband=band, networkmode=mode)

        self._call(write)

    def set_register(self, mode: str, plmn: str = "", rat: str = "") -> None:
        """Wybór sieci: mode '0' automatyczny, '1' ręczny z podanym PLMN."""

        def write(client: Client) -> None:
            _LOGGER.info("Ustawiam wybór sieci: tryb %s, PLMN %s, RAT %s", mode, plmn, rat)
            client.net.set_register(mode=mode, plmn=plmn, rat=rat)

        self._call(write)

    def set_wifi(self, enabled: bool, index: str | None = None) -> None:
        """Włącz lub wyłącz nadajniki Wi-Fi (wszystkie albo jeden, po indeksie).

        Zmienia wyłącznie pole wifienable w wlan/status-switch-settings, tak jak
        przełącznik w panelu routera; nazwy sieci i hasła nie są przesyłane.
        """

        def write(client: Client) -> None:
            current = client.wlan.status_switch_settings() or {}
            radios = [dict(radio) for radio in wifi_radios(current)]
            if not radios:
                raise RouterError("router nie udostępnia przełącznika Wi-Fi")
            if index is not None and all(str(r.get("index")) != index for r in radios):
                raise RouterError(f"brak nadajnika Wi-Fi o indeksie {index}")
            for radio in radios:
                if index is None or str(radio.get("index")) == index:
                    radio["wifienable"] = "1" if enabled else "0"
            _LOGGER.info(
                "Wi-Fi %s (%s)", "włączam" if enabled else "wyłączam", index or "wszystkie"
            )
            assert self._connection is not None
            self._connection.post_set(
                "wlan/status-switch-settings",
                {"radios": {"radio": radios}, "WifiRestart": 1},
            )

        self._call(write)

    def reboot(self) -> None:
        """Uruchom router ponownie. Sesja przestaje być ważna."""

        def write(client: Client) -> None:
            _LOGGER.warning("Uruchamiam router ponownie")
            assert self._connection is not None
            self._connection.post_set("device/control", {"Control": 1})

        try:
            self._call(write)
        except RouterConnectionError:
            # router potrafi zerwać połączenie przed odpowiedzią: restart i tak trwa
            _LOGGER.debug("Router nie odpowiedział na polecenie restartu", exc_info=True)
        finally:
            with self._lock:
                self._drop()
