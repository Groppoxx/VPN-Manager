from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

@dataclass
class Profile:
    id: str
    name: str
    provider: str
    path: str
    sha256: str
    remote_host: Optional[str] = None
    remote_port: Optional[int] = None
    proto: Optional[str] = None
    imported_at: Optional[str] = None
    last_used_at: Optional[str] = None
