# VPN Manager

A lightweight CLI to **organize and manage OpenVPN `.ovpn` profiles** (Hack The Box, TryHackMe, and custom) on Linux.  
It solves the common problem of having VPN files scattered across your downloads folder by importing them into a clean folder structure and letting you connect/disconnect easily.

## Why this exists

If you regularly download VPN configs from platforms like **Hack The Box** or **TryHackMe**, you quickly end up with:
- `.ovpn` files everywhere
- duplicated files with similar names
- no easy way to find “the right one”
- manual `sudo openvpn somefile.ovpn` every time

**vpn-manager** fixes that with:
- import + organization
- deduplication
- simple interactive connect/disconnect/status

## Features

- Import `.ovpn` files from `~/Downloads` and `~/Documents` (or custom folders)
- Organize profiles by provider: `hackthebox/`, `tryhackme/`, `custom/`
- **Deduplicate by SHA-256 hash** (real content-based dedupe)
- Replace older profile if same name but new content (optional backup)
- Sanitize profiles by removing `persist-key` (deprecated/ignored in modern OpenVPN)
- Connect/disconnect using OpenVPN daemon mode (PID + log management)
- `disconnect` stops OpenVPN even if it runs as root (`sudo kill`)
- `status` shows active profile + tun/tap interfaces
- Log and pid made readable **without sudo** (`sudo chown` after starting OpenVPN)

## Requirements

- Linux (Kali / Debian / Ubuntu recommended)
- `openvpn`
- Python **>= 3.11**
- `pipx` recommended (isolated install)

You also need a user with `sudo` privileges (OpenVPN requires root networking changes).

## Installation

### Option A — Recommended (pipx)

```bash
sudo apt update
sudo apt install -y openvpn python3 python3-pip

python3 -m pip install --user pipx
python3 -m pipx ensurepath
# restart your terminal session

# inside the repo folder
pipx install -e .
```

### Option B — pip (virtualenv)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Quick start

### 1) Import VPN profiles

Default import sources:
- `~/Downloads`
- `~/Documents`

```bash
vpn-manager import
```

Import from specific folders:

```bash
vpn-manager import --source ~/Downloads --source ~/SomeFolder
```

By default, `import` **moves** the `.ovpn` into vpn-manager storage.  
If you want to keep the original file, use **copy mode**:

```bash
vpn-manager import --copy
```

### 2) List imported profiles

```bash
vpn-manager list
```

### 3) Connect (interactive)

```bash
vpn-manager connect
```

Or connect by ID:

```bash
vpn-manager connect hackthebox:academy-regular
```

### 4) Check status

```bash
vpn-manager status
```

### 5) View logs

```bash
tail -f ~/.local/state/vpnmgr/openvpn.log
```

### 6) Disconnect

```bash
vpn-manager disconnect
```

### 7) Remove a profile

```bash
vpn-manager remove hackthebox:academy-regular
```

## Command reference

### `vpn-manager import`

Common options:

- `--source / -s` (repeatable): add source folders
- `--provider / -p`: force provider (`hackthebox`, `tryhackme`, `custom`)
- `--move/--copy`: move (default) or copy imported files
- `--replace/--no-replace`: if same filename but different content, replace it
- `--backup/--no-backup`: if replacing, keep a `.bak.<timestamp>` backup
- `--dry-run`: show what would happen without changing files
- `--sanitize/--no-sanitize`: remove `persist-key` line (default: on)
- `--disable-compression`: remove `compress/comp-lzo` and add `allow-compression no`
  - **Warning:** some VPN servers may require compression; use only if you know your provider supports it.

Examples:

```bash
vpn-manager import --dry-run
vpn-manager import -s ~/Downloads -s ~/VPNs --copy
vpn-manager import --provider hackthebox
```

### `vpn-manager connect`

- If you don’t pass an argument, it shows an interactive menu.
- If you pass an ID (like `hackthebox:academy-regular`), it connects directly.

### `vpn-manager disconnect`

- Stops the tracked OpenVPN process using `sudo kill -15`.
- If no OpenVPN processes remain, it attempts to bring down `tun0` (best-effort).

### `vpn-manager status`

Shows:
- active profile (if tracked)
- PID alive check
- tun/tap interfaces currently present

## Where vpn-manager stores everything

vpn-manager follows XDG-like paths:

- **Profiles**: `~/.local/share/vpnmgr/vpns/<provider>/`
- **Index**: `~/.local/share/vpnmgr/index.json`
- **Runtime state / logs**: `~/.local/state/vpnmgr/`

## Troubleshooting

### “PID alive: no” but tun0 exists
This usually happens when OpenVPN is running as root and regular `kill(pid, 0)` returns permission errors.
vpn-manager treats permission errors as **alive**, so this should be fixed in current versions.

### tun0 stays up after disconnect
Possible causes:
- Another OpenVPN process is still running
- The interface wasn’t brought down by OpenVPN (or routes persist)

Check:

```bash
pgrep -a openvpn
ip a | grep -E "tun|tap"
```

Then you can manually bring down `tun0`:

```bash
sudo ip link set tun0 down
```

### Log file “Permission denied”
vpn-manager attempts to `chown` the log file to your user after starting OpenVPN.  
If your sudo configuration blocks it, view it with:

```bash
sudo tail -f ~/.local/state/vpnmgr/openvpn.log
```

### OpenVPN warnings about compression
If you see compression-related warnings, you can import using:

```bash
vpn-manager import --disable-compression
```

But note: this may break compatibility with some VPN configs.

## Security notes

- Imported `.ovpn` files are set to permissions **600** when possible
- Sanitization removes `persist-key` by default because modern OpenVPN versions ignore it
- This tool does **not** modify certificates/keys inside your `.ovpn`; it only organizes and launches OpenVPN

## Uninstall

If installed via pipx:

```bash
pipx uninstall vpn-manager
```

The stored VPN files remain in:

- `~/.local/share/vpnmgr/`
- `~/.local/state/vpnmgr/`

Remove them manually if you want:

```bash
rm -rf ~/.local/share/vpnmgr ~/.local/state/vpnmgr
```

## Disclaimer

This project is intended for managing VPN configuration files for authorized environments.
You are responsible for complying with laws and platform rules.
