from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import List

from .config import STATE_DIR


def run_cmd(cmd: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, capture_output=True)


def is_process_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def detect_tun_interfaces() -> List[str]:
    p = run_cmd(
        [
            "bash",
            "-lc",
            "ip -o link show | awk -F': ' '{print $2}' | egrep '^(tun|tap)[0-9]+' || true",
        ]
    )
    if p.returncode != 0:
        return []
    return [x.strip() for x in p.stdout.splitlines() if x.strip()]


def wait_for_tun(max_seconds: float = 3.0) -> List[str]:
    end = time.time() + max_seconds
    last: List[str] = []
    while time.time() < end:
        last = detect_tun_interfaces()
        if last:
            return last
        time.sleep(0.2)
    return last


def start_openvpn(vpn_path: Path) -> tuple[int, Path, Path]:
    pidfile = STATE_DIR / "openvpn.pid"
    logfile = STATE_DIR / "openvpn.log"

    cmd = [
        "sudo",
        "openvpn",
        "--config",
        str(vpn_path),
        "--daemon",
        "--writepid",
        str(pidfile),
        "--log-append",
        str(logfile),
    ]
    p = subprocess.run(cmd)
    if p.returncode != 0:
        raise RuntimeError("openvpn failed")

    if not pidfile.exists():
        raise RuntimeError("pidfile not created")

    pid = int(pidfile.read_text().strip())

    user = os.environ.get("USER", "")
    if user:
        subprocess.run(["sudo", "chown", f"{user}:{user}", str(logfile)], check=False)
        subprocess.run(["sudo", "chown", f"{user}:{user}", str(pidfile)], check=False)

    return pid, pidfile, logfile


def stop_openvpn(pid: int) -> None:
    subprocess.run(["sudo", "kill", "-15", str(pid)], check=False)

    for _ in range(25):
        if not is_process_alive(pid):
            return
        time.sleep(0.1)


def any_openvpn_running() -> bool:
    out = run_cmd(["bash", "-lc", "pgrep -x openvpn >/dev/null && echo yes || echo no"]).stdout.strip()
    return out == "yes"


def try_bring_down_tun0() -> None:
    tuns = detect_tun_interfaces()
    if "tun0" in tuns:
        subprocess.run(["sudo", "ip", "link", "set", "tun0", "down"], check=False)