from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import List, Optional, Tuple

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def safe_name(name: str) -> str:
    name = name.strip().lower()
    name = re.sub(r"\s+", "-", name)
    name = re.sub(r"[^a-z0-9._-]", "", name)
    name = re.sub(r"-{2,}", "-", name)
    return name or "vpn"

def detect_provider(filename: str, content: str) -> str:
    s = (filename + "\n" + content).lower()
    if "hackthebox" in s or re.search(r"\bhtb\b", s):
        return "hackthebox"
    if "tryhackme" in s or re.search(r"\bthm\b", s):
        return "tryhackme"
    return "custom"

def parse_remote(content: str) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.lower().startswith("remote "):
            parts = line.split()
            host = parts[1] if len(parts) > 1 else None
            port = None
            proto = None
            if len(parts) > 2:
                try:
                    port = int(parts[2])
                except ValueError:
                    port = None
            if len(parts) > 3:
                proto = parts[3]
            return host, port, proto
    return None, None, None

def list_ovpn_files(sources: List[Path]) -> List[Path]:
    files: List[Path] = []
    for src in sources:
        src = src.expanduser()
        if not src.exists():
            continue
        if src.is_file() and src.suffix.lower() == ".ovpn":
            files.append(src)
            continue
        if src.is_dir():
            for p in src.glob("*.ovpn"):
                if p.is_file():
                    files.append(p)
    return sorted(files)

def sanitize_ovpn_text(text: str, disable_compression: bool) -> str:
    out_lines: List[str] = []
    removed_compress = False

    for line in text.splitlines():
        raw = line.strip()
        low = raw.lower()

        if low == "persist-key":
            continue

        if disable_compression and (low.startswith("comp-lzo") or low.startswith("compress")):
            removed_compress = True
            continue

        out_lines.append(line)

    if disable_compression and removed_compress:
        out_lines.append("")
        out_lines.append("# Added by vpnbox: disable compression (security hardening)")
        out_lines.append("allow-compression no")

    return "\n".join(out_lines).rstrip() + "\n"
