"""Stałe integracji Huawei LTE Router."""

from __future__ import annotations

DOMAIN = "huawei_lte_router"
MANUFACTURER = "Huawei"

CONF_SCAN_INTERVAL = "scan_interval"
CONF_PRESETS = "presets"

DEFAULT_URL = "http://192.168.8.1/"
DEFAULT_USERNAME = "admin"
DEFAULT_SCAN_INTERVAL = 30
MIN_SCAN_INTERVAL = 10

# Zwykłe żądania do routera
REQUEST_TIMEOUT = 15
# Skanowanie sieci operatorów trwa nawet 2–3 minuty
SCAN_TIMEOUT = 240

# Zestawy pasm proponowane na liście wyboru (filtrowane do pasm obsługiwanych
# przez router). Można je zmienić w opcjach integracji.
DEFAULT_PRESETS = "1+3+7+20, 1+3+7, 3+7, 1+3, 3, 7, 20"

SERVICE_SET_LTE_BANDS = "set_lte_bands"
SERVICE_SCAN_NETWORKS = "scan_networks"
ATTR_BANDS = "bands"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
