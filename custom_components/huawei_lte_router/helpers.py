"""Czysta logika bez Home Assistanta: maski pasm LTE, zestawy i parsowanie odczytów."""

from __future__ import annotations

from collections.abc import Iterable
import re
from typing import Any

# Maska "wszystkie pasma" w API Huawei
LTE_ALL = 0x7FFFFFFFFFFFFFFF
NETWORK_BAND_ALL = "3FFFFFFF"
ALL_BANDS_OPTION = "Wszystkie (auto)"

# Pasma używane, gdy router nie podaje listy obsługiwanych pasm
FALLBACK_BANDS = [1, 3, 7, 8, 20, 28, 32, 38, 40, 41]

# NetworkMode z /api/net/net-mode -> klucz opcji (tłumaczony w translations)
NETWORK_MODES: dict[str, str] = {
    "00": "auto",
    "03": "4g_only",
    "0302": "4g_3g",
    "0301": "4g_2g",
    "02": "3g_only",
    "0201": "3g_2g",
    "01": "2g_only",
}

# Rat z /api/net/current-plmn, /api/net/register i /api/net/plmn-list
RAT_NAMES = {"0": "2G", "2": "3G", "7": "4G", "12": "5G"}

# CurrentNetworkTypeEx z /api/monitoring/status
NETWORK_TYPES = {
    "0": "Brak usługi",
    "1": "GSM",
    "2": "GPRS",
    "3": "EDGE",
    "41": "WCDMA",
    "42": "HSDPA",
    "43": "HSUPA",
    "44": "HSPA",
    "45": "HSPA+",
    "46": "DC-HSPA+",
    "61": "TD-SCDMA",
    "101": "LTE",
    "1011": "LTE+",
    "111": "NR",
    "1021": "LTE+ NR",
}
CA_NETWORK_TYPES = {"1011", "1021"}

# ConnectionStatus z /api/monitoring/status
CONNECTION_STATUSES = {
    "900": "connecting",
    "901": "connected",
    "902": "disconnected",
    "903": "disconnecting",
}

# State z /api/net/plmn-list
PLMN_STATES = {"0": "unknown", "1": "available", "2": "current", "3": "forbidden"}

_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def band_bit(band: int) -> int:
    """Bit pasma LTE Bn w masce: 2^(n-1)."""
    return 1 << (band - 1)


def bands_to_mask(bands: Iterable[int]) -> int:
    mask = 0
    for band in bands:
        mask |= band_bit(band)
    return mask


def mask_to_bands(mask: int) -> list[int]:
    return [bit + 1 for bit in range(64) if mask >> bit & 1]


def parse_mask(value: Any) -> int | None:
    """Maska szesnastkowa z routera ('80045', '0x45') -> liczba."""
    if value is None:
        return None
    text = str(value).strip().lower().removeprefix("0x")
    if not text:
        return None
    try:
        return int(text, 16)
    except ValueError:
        return None


def format_mask(mask: int) -> str:
    """Maska w formacie, którego oczekuje router (szesnastkowo, bez 0x)."""
    return f"{mask:X}"


# Częstotliwość pasm LTE (MHz, nazwa zwyczajowa)
BAND_FREQUENCIES: dict[int, str] = {
    1: "2100",
    2: "1900",
    3: "1800",
    4: "1700",
    5: "850",
    7: "2600",
    8: "900",
    12: "700",
    13: "700",
    14: "700",
    17: "700",
    18: "800",
    19: "800",
    20: "800",
    25: "1900",
    26: "850",
    28: "700",
    29: "700",
    30: "2300",
    32: "1500",
    34: "2000",
    38: "2600",
    39: "1900",
    40: "2300",
    41: "2500",
    42: "3500",
    43: "3700",
    46: "5200",
    48: "3600",
}


def band_frequency(band: int) -> str | None:
    return BAND_FREQUENCIES.get(band)


# Pasma TDD (pozostałe z tabeli to FDD)
TDD_BANDS = {34, 38, 39, 40, 41, 42, 43, 46, 48}


def band_name(band: int) -> str:
    """3 -> 'B3 (1800 MHz)', 38 -> 'B38 (2600 MHz TDD)'."""
    frequency = band_frequency(band)
    if not frequency:
        return f"B{band}"
    duplex = " TDD" if band in TDD_BANDS else ""
    return f"B{band} ({frequency} MHz{duplex})"


def bands_label(bands: Iterable[int]) -> str:
    """[1, 3, 7] -> 'B1+B3+B7'."""
    return "+".join(f"B{band}" for band in sorted(set(bands)))


def bands_display(bands: Iterable[int]) -> str:
    """[1, 3, 7] -> 'B1+B3+B7 (2100/1800/2600 MHz)'."""
    ordered = sorted(set(bands))
    label = bands_label(ordered)
    frequencies = [band_frequency(band) or "?" for band in ordered]
    if not ordered or all(f == "?" for f in frequencies):
        return label
    return f"{label} ({'/'.join(frequencies)} MHz)"


def parse_bands(value: Any) -> list[int]:
    """Pasma z tekstu lub listy: 'B1+B3', '1,3', [1, 'B3'] -> [1, 3].

    Rzuca ValueError przy złym zapisie lub pustej liście.
    """
    if isinstance(value, str):
        parts = re.split(r"[+,;\s]+", value)
    elif isinstance(value, Iterable):
        parts = [str(item) for item in value]
    else:
        parts = [str(value)]
    bands: set[int] = set()
    for part in parts:
        part = part.strip().upper().removeprefix("B")
        if not part:
            continue
        if not part.isdigit() or not 1 <= int(part) <= 64:
            raise ValueError(f"nieprawidłowe pasmo: {part!r}")
        bands.add(int(part))
    if not bands:
        raise ValueError("pusta lista pasm")
    return sorted(bands)


def parse_presets(text: str) -> list[list[int]]:
    """'1+3+7+20, 3+7' -> [[1, 3, 7, 20], [3, 7]]; zestawy oddzielone przecinkiem,
    średnikiem lub nową linią, pasma w zestawie znakiem '+'."""
    presets: list[list[int]] = []
    for chunk in re.split(r"[,;\n]+", text or ""):
        chunk = chunk.strip()
        if not chunk:
            continue
        bands = parse_bands(chunk.replace(" ", "+"))
        if bands not in presets:
            presets.append(bands)
    return presets


def supported_bands(mode_list: dict[str, Any] | None) -> list[int]:
    """Pasma LTE obsługiwane przez router, z /api/net/net-mode-list.

    Lista zawiera pozycję "All bands" (0x7FFF...) i pozycje z rzeczywistymi
    pasmami; te drugie łączymy.
    """
    items = as_list(((mode_list or {}).get("LTEBandList") or {}).get("LTEBand"))
    mask = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        value = parse_mask(item.get("Value"))
        name = (item.get("Name") or "").lower()
        if value is None or value == LTE_ALL or name == "all bands":
            continue
        mask |= value
    return mask_to_bands(mask) if mask else list(FALLBACK_BANDS)


def available_modes(mode_list: dict[str, Any] | None) -> list[str]:
    """Kody NetworkMode obsługiwane przez router (AccessList), w stałej kolejności."""
    access_list = ((mode_list or {}).get("AccessList") or {}).get("Access")
    access = {str(item) for item in as_list(access_list)}
    if not access:
        return ["00", "03", "02", "01"]
    return [code for code in NETWORK_MODES if code in access]


def effective_bands(mask: int | None, supported: list[int]) -> list[int]:
    """Pasma faktycznie włączone: część wspólna maski i pasm routera."""
    if mask is None:
        return []
    return [band for band in supported if mask & band_bit(band)]


def is_all_bands(mask: int | None, supported: list[int]) -> bool:
    if mask is None:
        return False
    return mask == LTE_ALL or effective_bands(mask, supported) == supported


def preset_options(presets: list[list[int]], supported: list[int]) -> list[str]:
    """Etykiety zestawów do listy wyboru; tylko zestawy w pełni obsługiwane."""
    options = [ALL_BANDS_OPTION]
    for bands in presets:
        if bands and all(band in supported for band in bands):
            label = bands_display(bands)
            if label not in options and sorted(bands) != supported:
                options.append(label)
    return options


def current_preset(mask: int | None, supported: list[int]) -> str | None:
    if mask is None:
        return None
    if is_all_bands(mask, supported):
        return ALL_BANDS_OPTION
    bands = effective_bands(mask, supported)
    return bands_display(bands) if bands else None


def option_to_mask(option: str) -> int:
    """'B1+B3 (2100/1800 MHz)' lub 'B1+B3' -> maska; 'Wszystkie (auto)' -> wszystkie."""
    if option == ALL_BANDS_OPTION:
        return LTE_ALL
    return bands_to_mask(parse_bands(option.split("(")[0]))


def number(value: Any) -> float | None:
    """'-94dBm' -> -94.0, '15MHz' -> 15.0, '>=-51dBm' -> -51.0; brak -> None."""
    if value is None:
        return None
    match = _NUMBER.search(str(value))
    return float(match.group()) if match else None


def integer(value: Any) -> int | None:
    result = number(value)
    return int(result) if result is not None else None


def frequency_mhz(value: Any) -> float | None:
    """'1872500kHz' -> 1872.5 MHz."""
    result = number(value)
    if result is None or "khz" not in str(value).lower():
        return None
    return round(result / 1000, 1)


def tx_power(value: Any) -> dict[str, float]:
    """'PPusch:13dBm PPucch:-1dBm PSrs:0dBm' -> {'PPusch': 13.0, ...}."""
    return {
        name: float(val)
        for name, val in re.findall(r"(\w+):(-?\d+(?:\.\d+)?)", str(value or ""))
    }


def mcs(value: Any) -> dict[str, int]:
    """'mcsDownCarrier1Code0:17 mcsDownCarrier1Code1:17' -> {...: 17, ...}."""
    return {name: int(val) for name, val in re.findall(r"(\w+):(\d+)", str(value or ""))}


def as_list(value: Any) -> list[Any]:
    """xmltodict zwraca pojedynczy element jako słownik, a kilka jako listę."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


WIFI_BANDS = {"0": "2,4 GHz", "1": "5 GHz"}


def wifi_radios(section: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Nadajniki Wi-Fi z /api/wlan/status-switch-settings."""
    radios = as_list(((section or {}).get("radios") or {}).get("radio"))
    return [radio for radio in radios if isinstance(radio, dict) and "index" in radio]


def wifi_band_name(index: str) -> str:
    return WIFI_BANDS.get(str(index), f"#{index}")


def plmn_option(name: str, numeric: str, rat: str) -> str:
    """Etykieta sieci operatora: 'PLAY (26006) 4G'."""
    label = f"{(name or '').strip() or '?'} ({numeric})"
    rat_name = RAT_NAMES.get(str(rat or ""), "")
    return f"{label} {rat_name}".strip()


def parse_plmn_list(response: dict[str, Any] | None) -> list[dict[str, str]]:
    """Wynik skanowania /api/net/plmn-list jako lista słowników."""
    networks = as_list(((response or {}).get("Networks") or {}).get("Network"))
    result = []
    for network in networks:
        if not isinstance(network, dict) or not network.get("Numeric"):
            continue
        numeric = str(network.get("Numeric")).strip()
        rat = str(network.get("Rat") or "").strip()
        short_name = (network.get("ShortName") or "").strip()
        full_name = (network.get("FullName") or "").strip()
        result.append(
            {
                "numeric": numeric,
                "rat": rat,
                "name": full_name or short_name,
                "state": PLMN_STATES.get(str(network.get("State")), "unknown"),
                "label": plmn_option(short_name or full_name, numeric, rat),
            }
        )
    return result
