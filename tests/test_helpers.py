"""Testy czystej logiki: maski pasm, zestawy, parsowanie odczytów."""

from __future__ import annotations

import pytest

from custom_components.huawei_lte_router.helpers import (
    ALL_BANDS_OPTION,
    LTE_ALL,
    available_modes,
    band_name,
    bands_display,
    bands_label,
    bands_to_mask,
    current_preset,
    format_mask,
    frequency_mhz,
    mask_to_bands,
    mcs,
    number,
    option_to_mask,
    parse_bands,
    parse_mask,
    parse_plmn_list,
    parse_presets,
    preset_options,
    supported_bands,
    tx_power,
    wifi_band_name,
)

from .fake_router import INITIAL_STATE

B628 = [1, 3, 7, 8, 20, 28, 32, 38, 41]


def test_mask_round_trip() -> None:
    # maska ustawiona dziś w routerze: B1+B3+B7+B20
    assert parse_mask("80045") == 0x80045
    assert mask_to_bands(0x80045) == [1, 3, 7, 20]
    assert bands_to_mask([1, 3, 7, 20]) == 0x80045
    assert format_mask(bands_to_mask([3, 7])) == "44"
    assert parse_mask("0x45") == 0x45
    assert parse_mask("") is None
    assert parse_mask("xyz") is None


def test_supported_bands_from_mode_list() -> None:
    assert supported_bands(INITIAL_STATE["mode_list"]) == B628
    # pojedyncza pozycja (xmltodict daje słownik, nie listę)
    single = {"LTEBandList": {"LTEBand": {"Name": "", "Value": "45"}}}
    assert supported_bands(single) == [1, 3, 7]
    # brak listy: zestaw zapasowy
    assert 3 in supported_bands({})


def test_available_modes() -> None:
    assert available_modes(INITIAL_STATE["mode_list"]) == ["00", "03", "02"]
    assert available_modes({"AccessList": {"Access": "03"}}) == ["03"]
    assert available_modes(None) == ["00", "03", "02", "01"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("B1+B3+B7", [1, 3, 7]),
        ("1,3, 7", [1, 3, 7]),
        ("b20 b3", [3, 20]),
        ([1, "B3", "7"], [1, 3, 7]),
        ("3+3", [3]),
    ],
)
def test_parse_bands(value, expected) -> None:
    assert parse_bands(value) == expected


@pytest.mark.parametrize("value", ["", "B0", "B65", "abc", "+"])
def test_parse_bands_invalid(value) -> None:
    with pytest.raises(ValueError):
        parse_bands(value)


def test_presets_and_options() -> None:
    presets = parse_presets("1+3+7+20, 3+7; 2+4, 3+7, 1+3+7+8+20+28+32+38+41")
    assert presets == [[1, 3, 7, 20], [3, 7], [2, 4], [1, 3, 7, 8, 20, 28, 32, 38, 41]]
    # B2/B4 nieobsługiwane, a zestaw wszystkich pasm to "Wszystkie (auto)"
    assert preset_options(presets, B628) == [ALL_BANDS_OPTION, "B1+B3+B7+B20 (2100/1800/2600/800 MHz)", "B3+B7 (1800/2600 MHz)"]


def test_current_preset() -> None:
    assert current_preset(0x80045, B628) == "B1+B3+B7+B20 (2100/1800/2600/800 MHz)"
    assert current_preset(LTE_ALL, B628) == ALL_BANDS_OPTION
    assert current_preset(bands_to_mask(B628), B628) == ALL_BANDS_OPTION
    # bity spoza pasm routera są pomijane
    assert current_preset(0x80045 | bands_to_mask([2]), B628) == "B1+B3+B7+B20 (2100/1800/2600/800 MHz)"
    assert current_preset(None, B628) is None
    assert option_to_mask(ALL_BANDS_OPTION) == LTE_ALL
    assert option_to_mask("B3+B7") == 0x44
    assert bands_label([7, 3, 3]) == "B3+B7"


def test_band_frequencies() -> None:
    assert band_name(1) == "B1 (2100 MHz)"
    assert band_name(7) == "B7 (2600 MHz)"
    assert band_name(38) == "B38 (2600 MHz TDD)"
    assert band_name(64) == "B64"
    assert bands_display([7, 1, 3]) == "B1+B3+B7 (2100/1800/2600 MHz)"
    assert bands_display([3, 64]) == "B3+B64 (1800/? MHz)"
    assert bands_display([64]) == "B64"
    # etykieta z częstotliwościami wraca do tej samej maski
    assert option_to_mask("B1+B3+B7 (2100/1800/2600 MHz)") == 0x45
    assert wifi_band_name("0") == "2,4 GHz"
    assert wifi_band_name("1") == "5 GHz"


def test_value_parsing() -> None:
    assert number("-94dBm") == -94
    assert number("-7.0dB") == -7.0
    assert number(">=-51dBm") == -51
    assert number("") is None
    assert number(None) is None
    assert frequency_mhz("1872500kHz") == 1872.5
    assert frequency_mhz("") is None
    assert tx_power("PPusch:13dBm PPucch:-1dBm PSrs:0dBm PPrach:-8dBm") == {
        "PPusch": 13.0,
        "PPucch": -1.0,
        "PSrs": 0.0,
        "PPrach": -8.0,
    }
    assert mcs("mcsDownCarrier1Code0:17 mcsDownCarrier1Code1:16") == {
        "mcsDownCarrier1Code0": 17,
        "mcsDownCarrier1Code1": 16,
    }


def test_parse_plmn_list() -> None:
    networks = parse_plmn_list(INITIAL_STATE["plmn_list"])
    assert [n["label"] for n in networks] == [
        "PLAY (26006) 4G",
        "Orange (26003) 4G",
        "Plus (26001) 4G",
    ]
    assert [n["state"] for n in networks] == ["current", "available", "forbidden"]
    # jedna sieć: słownik zamiast listy
    single = {"Networks": {"Network": {"Numeric": "26002", "ShortName": "T-Mobile", "Rat": "2"}}}
    assert parse_plmn_list(single)[0]["label"] == "T-Mobile (26002) 3G"
    assert parse_plmn_list({"Networks": None}) == []
