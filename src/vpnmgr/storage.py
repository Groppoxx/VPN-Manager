from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, Optional

from .config import ACTIVE_PATH, INDEX_PATH
from .models import Profile

def now_iso_local() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")

def load_index() -> Dict[str, Any]:
    if not INDEX_PATH.exists():
        return {"profiles": {}}
    return json.loads(INDEX_PATH.read_text(encoding="utf-8"))

def save_index(index: Dict[str, Any]) -> None:
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")

def get_profiles(index: Dict[str, Any]) -> Dict[str, Profile]:
    out: Dict[str, Profile] = {}
    raw = index.get("profiles", {})
    for pid, data in raw.items():
        out[pid] = Profile(
            id=pid,
            name=data.get("name", pid),
            provider=data.get("provider", "custom"),
            path=data.get("path"),
            sha256=data.get("sha256"),
            remote_host=data.get("remote_host"),
            remote_port=data.get("remote_port"),
            proto=data.get("proto"),
            imported_at=data.get("imported_at"),
            last_used_at=data.get("last_used_at"),
        )
    return out

def write_active(active: Dict[str, Any]) -> None:
    ACTIVE_PATH.parent.mkdir(parents=True, exist_ok=True)
    ACTIVE_PATH.write_text(json.dumps(active, indent=2), encoding="utf-8")

def read_active() -> Optional[Dict[str, Any]]:
    if not ACTIVE_PATH.exists():
        return None
    try:
        return json.loads(ACTIVE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None

def clear_active() -> None:
    ACTIVE_PATH.unlink(missing_ok=True)