from __future__ import annotations
import os
from pathlib import Path

XDG_DATA = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
XDG_STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state"))
XDG_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))

DATA_DIR = XDG_DATA / "vpnbox"
STATE_DIR = XDG_STATE / "vpnbox"
CONFIG_DIR = XDG_CONFIG / "vpnbox"

VPNS_DIR = DATA_DIR / "vpns"
INDEX_PATH = DATA_DIR / "index.json"
ACTIVE_PATH = STATE_DIR / "active.json"

DEFAULT_SOURCES = [Path.home() / "Downloads", Path.home() / "Documents"]
PROVIDERS = ["hackthebox", "tryhackme", "custom"]

def ensure_dirs() -> None:
    VPNS_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    for p in PROVIDERS:
        (VPNS_DIR / p).mkdir(parents=True, exist_ok=True)
