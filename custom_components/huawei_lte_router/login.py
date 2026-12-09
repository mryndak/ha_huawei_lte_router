"""Logowanie do routera, zgodne z huawei-lte-api 1.11 (stabilny HA) i 3.x.

Nowsze interfejsy Huawei ("emui webui 6.0", np. B628-265, H112-370) zgłaszają
password_type=4, ale odrzucają stare logowanie SHA256 przez user/login błędem
108006: wymagają logowania SCRAM (user/challenge_login +
user/authentication_login). Biblioteka huawei-lte-api obsługuje je od wersji
3.0, a Home Assistant w wersji stabilnej dostarcza 1.11. Gdy zainstalowana
biblioteka nie zna SCRAM, używamy poniższej implementacji, przeniesionej
z huawei-lte-api 3.0 (LGPL-3.0, autor Adam Schubert i współtwórcy).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Any

from huawei_lte_api.api.User import User
from huawei_lte_api.enums.user import PasswordTypeEnum
from huawei_lte_api.exceptions import (
    ResponseErrorException,
    ResponseErrorLoginRequiredException,
    ResponseErrorNotSupportedException,
)
from huawei_lte_api.Session import Session


class ScramUnavailableError(Exception):
    """Router nie obsługuje SCRAM: można wrócić do starego logowania."""


def library_supports_scram() -> bool:
    return hasattr(User, "_login_scram")


def scram_client_proof(
    password: str, salt: bytes, iterations: int, first_nonce: str, server_nonce: str
) -> tuple[str, str]:
    """Dowód klienta i oczekiwany podpis serwera.

    Uwaga: to NIE jest czyste RFC 5802. Oprogramowanie routera woła
    CryptoJS.HmacSHA256(wiadomość, klucz) z zamienioną kolejnością, więc klucz
    i wiadomość są zamienione względem RFC (implementacja zgodna z RFC jest
    odrzucana błędem 108006).
    """
    auth_message = f"{first_nonce},{server_nonce},{server_nonce}".encode()
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, 32)
    client_key = hmac.new(b"Client Key", salted, hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    client_signature = hmac.new(auth_message, stored_key, hashlib.sha256).digest()
    client_proof = bytes(a ^ b for a, b in zip(client_key, client_signature)).hex()
    server_key = hmac.new(b"Server Key", salted, hashlib.sha256).digest()
    server_signature = hmac.new(auth_message, server_key, hashlib.sha256).hexdigest()
    return client_proof, server_signature


def _login_scram(session: Session, username: str, password: str) -> None:
    first_nonce = secrets.token_hex(32)
    try:
        challenge: Any = session.post_get(
            "user/challenge_login",
            {"username": username, "firstnonce": first_nonce, "mode": 1},
            refresh_csrf=True,
        )
    except (ResponseErrorNotSupportedException, ResponseErrorLoginRequiredException) as err:
        raise ScramUnavailableError from err
    if not isinstance(challenge, dict) or not {"salt", "iterations", "servernonce"} <= challenge.keys():
        raise ScramUnavailableError

    server_nonce = challenge["servernonce"]
    proof, expected_signature = scram_client_proof(
        password,
        bytes.fromhex(challenge["salt"]),
        int(challenge["iterations"]),
        first_nonce,
        server_nonce,
    )
    result: Any = session.post_get(
        "user/authentication_login",
        {"clientproof": proof, "finalnonce": server_nonce},
        refresh_csrf=True,
    )
    signature = result.get("serversignature") if isinstance(result, dict) else None
    if not isinstance(signature, str) or not hmac.compare_digest(signature, expected_signature):
        raise ResponseErrorException("Missing or invalid server signature", 0)


def login(session: Session, username: str, password: str) -> User:
    """Zaloguj sesję; zwraca obiekt User (potrzebny do wylogowania).

    Błędy logowania przychodzą jako wyjątki ResponseErrorException z kodem
    (108001/108002/108006: złe dane, 108007: blokada po zbyt wielu próbach).
    """
    user = User(session)
    if not password:
        return user
    if library_supports_scram():
        user.login(username, password, force_new_login=True)
        return user

    try:
        state = user.state_login()
    except ResponseErrorNotSupportedException:
        return user
    password_type = PasswordTypeEnum(int(state.get("password_type", 0)))
    if password_type == PasswordTypeEnum.SHA256:
        try:
            _login_scram(session, username, password)
            return user
        except ScramUnavailableError:
            # sonda mogła zużyć tokeny CSRF potrzebne do starego logowania
            if not session.request_verification_tokens:
                session.reload()
    user._login(username, password, password_type)  # noqa: SLF001
    return user
