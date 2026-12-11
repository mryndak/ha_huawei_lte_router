"""Atrapa routera Huawei B628 (API HiLink) jako prawdziwy serwer HTTP.

Integracja rozmawia z nim przez bibliotekę huawei-lte-api tak samo jak z
routerem: logowanie z haszem SHA256 i tokenami CSRF, sesja w ciasteczku,
odczyty XML i zapisy ustawień sieci.
"""

from __future__ import annotations

import base64
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import secrets
import threading
from typing import Any
from xml.etree import ElementTree

from custom_components.huawei_lte_router.login import scram_client_proof

PASSWORD = "tajne-haslo"
USERNAME = "admin"
SERIAL = "TEST1234567890"

# Przykładowe odpowiedzi API routera B628-265 (dane testowe)
INITIAL_STATE: dict[str, Any] = {
    "signal": {
        "pci": "164", "sc": "", "cell_id": "7692350", "rsrq": "-7.0dB", "rsrp": "-94dBm",
        "rssi": "-71dBm", "sinr": "16dB", "rscp": "", "ecio": "", "mode": "7",
        "ulbandwidth": "15MHz", "dlbandwidth": "15MHz",
        "txpower": "PPusch:13dBm PPucch:-1dBm PSrs:0dBm PPrach:-8dBm", "tdd": "",
        "ul_mcs": "mcsUpCarrier1:22", "dl_mcs": "mcsDownCarrier1Code0:17 mcsDownCarrier1Code1:17",
        "earfcn": "DL:1875 UL:19875", "rrc_status": "", "rac": "", "lac": "", "tac": "23051",
        "band": "3", "nei_cellid": "No1:162No2:164", "plmn": "26006", "ims": "0",
        "wdlfreq": "", "lteulfreq": "17775", "ltedlfreq": "18725", "transmode": "TM[4]",
        "enodeb_id": "0030048", "cqi0": "15", "cqi1": "14", "ulfrequency": "1777500kHz",
        "dlfrequency": "1872500kHz", "arfcn": "", "bsic": "", "rxlev": "",
    },
    "status": {
        "ConnectionStatus": "901", "SignalIcon": "5", "CurrentNetworkType": "19",
        "CurrentServiceDomain": "3", "RoamingStatus": "0", "simlockStatus": "0",
        "PrimaryDns": "193.47.158.254", "SecondaryDns": "193.47.158.255", "flymode": "0",
        "ServiceStatus": "2", "SimStatus": "1", "WifiStatus": "1",
        "CurrentNetworkTypeEx": "1011", "maxsignal": "5", "classify": "cpe",
    },
    "traffic": {
        "CurrentConnectTime": "258", "CurrentUpload": "7177326",
        "CurrentDownload": "645152570", "CurrentDownloadRate": "9796",
        "CurrentUploadRate": "200817", "TotalUpload": "297895585",
        "TotalDownload": "1019194010", "TotalConnectTime": "1054", "showtraffic": "1",
    },
    "plmn": {
        "State": "1", "FullName": "PLAY", "ShortName": "PLAY", "Numeric": "26006",
        "Rat": "7", "Spn": "",
    },
    "net_mode": {"NetworkMode": "03", "NetworkBand": "3FFFFFFF", "LTEBand": "80045"},
    "register": {"Mode": "0", "Plmn": "", "Rat": ""},
    "information": {
        "DeviceName": "B628-265", "SerialNumber": SERIAL, "Imei": "000000000000000",
        "HardwareVersion": "WL1B628M", "SoftwareVersion": "10.0.5.1(H203SP1C983)",
        "WebUIVersion": "WEBUI 10.0.5.1(W2SP5C7201)", "WanIPAddress": "10.104.128.245",
        "ProductFamily": "LTE", "Classify": "cpe", "workmode": "LTE", "Mccmnc": "26006",
    },
    "basic_information": {
        "productfamily": "LTE", "classify": "cpe", "multimode": "0",
        "devicename": "B628-265", "spreadname_en": "HUAWEI 4G CPE Pro 2",
    },
    "mode_list": {
        "AccessList": {"Access": ["00", "02", "03"]},
        "BandList": {"Band": [
            {"Name": "", "Value": "2000000400000"},
            {"Name": "All bands", "Value": "3fffffff"},
        ]},
        "LTEBandList": {"LTEBand": [
            {"Name": "", "Value": "120880800c5"},
            {"Name": "All bands", "Value": "7fffffffffffffff"},
        ]},
    },
    "wifi": {
        "radios": {"radio": [
            {"wifienable": "1", "index": "0", "ID": "InternetGatewayDevice.X_Config.Wifi.Radio.1."},
            {"wifienable": "1", "index": "1", "ID": "InternetGatewayDevice.X_Config.Wifi.Radio.2."},
        ]},
    },
    "plmn_list": {
        "Networks": {"Network": [
            {"Index": "0", "State": "2", "FullName": "PLAY", "ShortName": "PLAY",
             "Numeric": "26006", "Rat": "7"},
            {"Index": "1", "State": "1", "FullName": "Orange PL", "ShortName": "Orange",
             "Numeric": "26003", "Rat": "7"},
            {"Index": "2", "State": "3", "FullName": "Plus", "ShortName": "Plus",
             "Numeric": "26001", "Rat": "7"},
        ]},
    },
}

GET_ROUTES = {
    "device/signal": "signal",
    "monitoring/status": "status",
    "monitoring/traffic-statistics": "traffic",
    "net/current-plmn": "plmn",
    "net/net-mode": "net_mode",
    "net/register": "register",
    "device/information": "information",
    "device/basic_information": "basic_information",
    "net/net-mode-list": "mode_list",
    "net/plmn-list": "plmn_list",
    "wlan/status-switch-settings": "wifi",
}
# Odczyty dostępne bez logowania (jak w prawdziwym routerze)
PUBLIC = {"device/basic_information"}


def _to_xml(value: Any, tag: str) -> str:
    if isinstance(value, dict):
        inner = "".join(_xml_items(value))
        return f"<{tag}>{inner}</{tag}>"
    text = "" if value is None else str(value)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return f"<{tag}>{text}</{tag}>"


def _xml_items(data: dict[str, Any]) -> list[str]:
    items = []
    for key, value in data.items():
        if isinstance(value, list):
            items.extend(_to_xml(item, key) for item in value)
        else:
            items.append(_to_xml(value, key))
    return items


def response(data: Any) -> bytes:
    body = data if isinstance(data, str) else "".join(_xml_items(data))
    return f'<?xml version="1.0" encoding="UTF-8"?><response>{body}</response>'.encode()


def error(code: int) -> bytes:
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><error><code>{code}</code>'
        "<message></message></error>"
    ).encode()


class FakeRouter:
    """Stan routera i licznik zdarzeń do sprawdzania w testach."""

    def __init__(self) -> None:
        self.state = copy.deepcopy(INITIAL_STATE)
        self.password = PASSWORD
        self.sessions: set[str] = set()
        self.logins = 0
        self.failed_logins = 0
        self.scans = 0
        self.writes: list[tuple[str, Any]] = []
        self.reboots = 0
        self.offline = False
        # B628 z "emui webui 6.0" loguje przez SCRAM; False: stare logowanie SHA256
        self.scram = True
        self.challenges: dict[str, dict[str, str]] = {}
        # Jak sieć wybiera pasmo główne po zmianie pasm: dopóki obecne pasmo jest
        # dozwolone, połączenie zostaje na nim; inaczej router łączy się na
        # pierwszym dozwolonym paśmie z tej listy (priorytety sieci).
        self.network_priority = [1, 3, 7, 20]
        # True: sieć przenosi połączenie przy każdej zmianie pasm
        self.reattach_on_change = False
        # Pasma bez zasięgu: router nie połączy się na nich
        self.no_coverage: set[int] = set()
        self.lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}/"

    def start(self) -> None:
        router = self

        class Handler(_Handler):
            pass

        Handler.router = router
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(5)

    def select_primary_band(self) -> None:
        """Pasmo główne po zmianie dozwolonych pasm (wywoływane pod blokadą)."""
        mask = int(self.state["net_mode"]["LTEBand"], 16)
        allowed = [band for band in range(1, 65) if mask >> (band - 1) & 1]
        signal = self.state["signal"]
        current = int(signal["band"]) if signal["band"] else None
        if current in allowed and not self.reattach_on_change:
            return
        for band in self.network_priority:
            if band in allowed and band not in self.no_coverage:
                signal["band"] = str(band)
                return
        signal["band"] = ""

    def expire_sessions(self) -> None:
        with self.lock:
            self.sessions.clear()

    @staticmethod
    def password_hash(username: str, password: str, token: str) -> str:
        inner = base64.b64encode(hashlib.sha256(password.encode()).hexdigest().encode())
        concatenated = username.encode() + inner + token.encode()
        return base64.b64encode(hashlib.sha256(concatenated).hexdigest().encode()).decode()


class _Handler(BaseHTTPRequestHandler):
    router: FakeRouter

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass

    # --- pomocnicze -----------------------------------------------------------

    def _session(self) -> str | None:
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "SessionID":
                return value
        return None

    def _logged_in(self) -> bool:
        return self._session() in self.router.sessions

    def _logged_in_now(self) -> None:
        with self.router.lock:
            self.router.sessions.add(self._session() or "")
            self.router.logins += 1

    def _send(self, body: bytes, headers: dict[str, str] | None = None, ctype: str = "text/xml") -> None:
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype}; charset=UTF-8")
        self.send_header("Content-Length", str(len(body)))
        if self._session() is None:
            self.send_header("Set-Cookie", f"SessionID={secrets.token_hex(16)}; path=/")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict[str, str]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            root = ElementTree.fromstring(raw)
        except ElementTree.ParseError:
            self.xml = None
            return {}
        self.xml = root
        return {child.tag: (child.text or "") for child in root}

    # --- żądania --------------------------------------------------------------

    def do_GET(self) -> None:  # noqa: N802
        router = self.router
        if router.offline:
            self.close_connection = True
            self.connection.close()
            return
        path = self.path.split("?")[0].lstrip("/")
        if path in ("", "html/index.html"):
            tokens = [secrets.token_hex(16), secrets.token_hex(16)]
            html = "".join(f'<meta name="csrf_token" content="{t}">' for t in tokens)
            self._send(f"<html><head>{html}</head></html>".encode(), ctype="text/html")
            return
        if path == "api/webserver/SesTokInfo":
            self._send(response({"SesInfo": "x", "TokInfo": secrets.token_hex(16)}))
            return
        if path == "api/user/state-login":
            state = "0" if self._logged_in() else "-1"
            self._send(response({"State": state, "Username": "admin", "password_type": "4"}))
            return
        endpoint = path.removeprefix("api/")
        key = GET_ROUTES.get(endpoint)
        if key is None or key not in router.state:
            self._send(error(100002))
            return
        if endpoint not in PUBLIC and not self._logged_in():
            self._send(error(100003))
            return
        with router.lock:
            if key == "plmn_list":
                router.scans += 1
            data = copy.deepcopy(router.state[key])
        self._send(response(data))

    def do_POST(self) -> None:  # noqa: N802
        router = self.router
        if router.offline:
            self.close_connection = True
            self.connection.close()
            return
        endpoint = self.path.split("?")[0].lstrip("/").removeprefix("api/")
        body = self._body()
        token = self.headers.get("__RequestVerificationToken") or ""

        if endpoint == "user/challenge_login":
            if not router.scram:
                # starszy firmware: brak SCRAM, klient wraca do logowania SHA256
                self._send(error(100002))
                return
            if body.get("username") != USERNAME:
                router.failed_logins += 1
                self._send(error(108006))
                return
            challenge = {
                "salt": secrets.token_hex(32),
                "iterations": "100",
                "servernonce": body["firstnonce"] + secrets.token_hex(16),
                "firstnonce": body["firstnonce"],
            }
            router.challenges[self._session() or ""] = challenge
            self._send(
                response({k: challenge[k] for k in ("salt", "iterations", "servernonce")}),
                {"__RequestVerificationToken": secrets.token_hex(16)},
            )
            return
        if endpoint == "user/authentication_login":
            challenge = router.challenges.pop(self._session() or "", None)
            if challenge is None or body.get("finalnonce") != challenge["servernonce"]:
                self._send(error(108006))
                return
            proof, signature = scram_client_proof(
                router.password,
                bytes.fromhex(challenge["salt"]),
                int(challenge["iterations"]),
                challenge["firstnonce"],
                challenge["servernonce"],
            )
            if body.get("clientproof") != proof:
                router.failed_logins += 1
                self._send(error(108006))
                return
            self._logged_in_now()
            self._send(
                response({"serversignature": signature, "rsan": "00", "rsae": "010001"}),
                {
                    "__RequestVerificationTokenone": secrets.token_hex(16),
                    "__RequestVerificationTokentwo": secrets.token_hex(16),
                },
            )
            return
        if endpoint == "user/login":
            expected = router.password_hash(USERNAME, router.password, token)
            if body.get("Username") != USERNAME or body.get("Password") != expected:
                router.failed_logins += 1
                self._send(error(108006))
                return
            self._logged_in_now()
            self._send(
                response("OK"),
                {
                    "__RequestVerificationTokenone": secrets.token_hex(16),
                    "__RequestVerificationTokentwo": secrets.token_hex(16),
                },
            )
            return
        if not self._logged_in():
            self._send(error(100003))
            return
        if endpoint == "user/logout":
            router.sessions.discard(self._session())
            self._send(response("OK"))
            return
        if endpoint == "net/net-mode":
            with router.lock:
                router.writes.append((endpoint, body))
                router.state["net_mode"] = {
                    "NetworkMode": body["NetworkMode"],
                    "NetworkBand": body["NetworkBand"],
                    "LTEBand": body["LTEBand"],
                }
                router.select_primary_band()
            self._send(response("OK"), {"__RequestVerificationToken": secrets.token_hex(16)})
            return
        if endpoint == "wlan/status-switch-settings":
            radios = [
                {child.tag: (child.text or "") for child in radio}
                for radio in self.xml.iter("radio")
            ]
            known = {r["index"]: r for r in router.state["wifi"]["radios"]["radio"]}
            # router przyjmuje tylko pełną listę nadajników w niezmienionej postaci
            if (
                body.get("WifiRestart") != "1"
                or sorted(r.get("index") for r in radios) != sorted(known)
                or any(
                    {k: v for k, v in r.items() if k != "wifienable"}
                    != {k: v for k, v in known[r["index"]].items() if k != "wifienable"}
                    for r in radios
                )
            ):
                self._send(error(125003))
                return
            with router.lock:
                router.writes.append((endpoint, radios))
                router.state["wifi"]["radios"]["radio"] = radios
            self._send(response("OK"), {"__RequestVerificationToken": secrets.token_hex(16)})
            return
        if endpoint == "device/control":
            with router.lock:
                router.writes.append((endpoint, body))
                if body.get("Control") == "1":
                    router.reboots += 1
                    router.sessions.clear()
            self._send(response("OK"))
            return
        if endpoint == "net/register":
            with router.lock:
                router.writes.append((endpoint, body))
                router.state["register"] = {
                    "Mode": body["Mode"], "Plmn": body["Plmn"], "Rat": body["Rat"],
                }
                if body["Mode"] == "1":
                    for network in router.state["plmn_list"]["Networks"]["Network"]:
                        if network["Numeric"] == body["Plmn"]:
                            router.state["plmn"].update(
                                FullName=network["FullName"],
                                ShortName=network["ShortName"],
                                Numeric=network["Numeric"],
                                Rat=network["Rat"],
                            )
            self._send(response("OK"), {"__RequestVerificationToken": secrets.token_hex(16)})
            return
        self._send(error(100002))
