from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.prompt import Confirm, Prompt
from rich.table import Table

from .config import DEFAULT_SOURCES, PROVIDERS, VPNS_DIR, ensure_dirs
from .models import Profile
from .openvpn import (
    any_openvpn_running,
    detect_tun_interfaces,
    is_process_alive,
    start_openvpn,
    stop_openvpn,
    try_bring_down_tun0,
    wait_for_tun,
)
from .ovpn import (
    detect_provider,
    list_ovpn_files,
    parse_remote,
    safe_name,
    sanitize_ovpn_text,
    sha256_bytes,
)
from .storage import clear_active, get_profiles, load_index, now_iso_local, read_active, save_index, write_active

app = typer.Typer(add_completion=False, no_args_is_help=True)
console = Console()


def choose_profile_interactive(profiles: dict[str, Profile]) -> Profile:
    items = list(sorted(profiles.values(), key=lambda p: (p.provider, p.name)))

    table = Table(title="Elige una VPN")
    table.add_column("#", justify="right")
    table.add_column("Proveedor")
    table.add_column("Nombre")
    table.add_column("Remote")

    for i, p in enumerate(items, start=1):
        remote = "-"
        if p.remote_host:
            remote = p.remote_host + (f":{p.remote_port}" if p.remote_port else "")
        table.add_row(str(i), p.provider, p.name, remote)

    console.print(table)

    choice = Prompt.ask("Número", default="1")
    try:
        n = int(choice)
        if not (1 <= n <= len(items)):
            raise ValueError
    except ValueError:
        console.print("[red]Selección inválida.[/red]")
        raise typer.Exit(2)

    return items[n - 1]


@app.command("import")
def import_vpns(
    source: List[Path] = typer.Option(None, "--source", "-s", help="Carpetas fuente. Repite -s varias veces."),
    provider: Optional[str] = typer.Option(None, "--provider", "-p", help="Forzar proveedor: hackthebox|tryhackme|custom."),
    move: bool = typer.Option(True, "--move/--copy", help="Mover o copiar (default: mover)."),
    replace: bool = typer.Option(True, "--replace/--no-replace", help="Reemplazar si mismo nombre pero distinto contenido."),
    backup: bool = typer.Option(True, "--backup/--no-backup", help="Si reemplaza, guarda .bak.<timestamp>."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Simula sin tocar archivos."),
    sanitize: bool = typer.Option(True, "--sanitize/--no-sanitize", help="Quita persist-key (deprecado)."),
    disable_compression: bool = typer.Option(False, "--disable-compression", help="Hardening: quita compresión (puede romper compatibilidad)."),
):
    ensure_dirs()
    sources = source if source else DEFAULT_SOURCES

    if provider and provider not in PROVIDERS:
        console.print(f"[red]Proveedor inválido[/red]. Usa: {', '.join(PROVIDERS)}")
        raise typer.Exit(2)

    candidates = list_ovpn_files(sources)
    if not candidates:
        console.print("[yellow]No encontré .ovpn en las rutas dadas.[/yellow]")
        raise typer.Exit(0)

    index = load_index()
    profiles = get_profiles(index)
    hashes_existing = {p.sha256: p.id for p in profiles.values() if p.sha256}

    imported = skipped = replaced_count = 0

    for src_path in candidates:
        original_bytes = src_path.read_bytes()
        text = original_bytes.decode("utf-8", errors="ignore")

        final_text = text
        if sanitize or disable_compression:
            final_text = sanitize_ovpn_text(text, disable_compression=disable_compression)
        final_bytes = final_text.encode("utf-8", errors="ignore")

        h = sha256_bytes(final_bytes)
        if h in hashes_existing:
            skipped += 1
            continue

        prov = provider if provider else detect_provider(src_path.name, text)
        if prov not in PROVIDERS:
            prov = "custom"

        base_name = safe_name(src_path.stem)
        dest_dir = VPNS_DIR / prov
        dest_path = dest_dir / f"{base_name}.ovpn"
        remote_host, remote_port, proto = parse_remote(text)

        if dest_path.exists():
            old_hash = sha256_bytes(dest_path.read_bytes())
            if old_hash == h:
                skipped += 1
                continue

            if not replace:
                i = 2
                while (dest_dir / f"{base_name}-{i}.ovpn").exists():
                    i += 1
                dest_path = dest_dir / f"{base_name}-{i}.ovpn"
            else:
                replaced_count += 1
                if backup:
                    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
                    bak_path = dest_dir / f"{base_name}.ovpn.bak.{ts}"
                    if not dry_run:
                        shutil.move(str(dest_path), str(bak_path))
                else:
                    if not dry_run:
                        dest_path.unlink(missing_ok=True)

        profile_id = f"{prov}:{base_name}"
        if profile_id in profiles:
            j = 2
            while f"{prov}:{base_name}-{j}" in profiles:
                j += 1
            base_name = f"{base_name}-{j}"
            dest_path = dest_dir / f"{base_name}.ovpn"
            profile_id = f"{prov}:{base_name}"

        console.print(
            f"[cyan]{'MOVE' if move else 'COPY'}[/cyan] {src_path} -> {dest_path}"
            + (" [yellow](dry-run)[/yellow]" if dry_run else "")
        )

        if not dry_run:
            dest_dir.mkdir(parents=True, exist_ok=True)

            modified = (final_bytes != original_bytes)
            if modified:
                dest_path.write_bytes(final_bytes)
                if move:
                    src_path.unlink(missing_ok=True)
            else:
                if move:
                    shutil.move(str(src_path), str(dest_path))
                else:
                    shutil.copy2(str(src_path), str(dest_path))

            try:
                dest_path.chmod(0o600)
            except Exception:
                pass

        index.setdefault("profiles", {})[profile_id] = {
            "name": base_name,
            "provider": prov,
            "path": str(dest_path),
            "sha256": h,
            "remote_host": remote_host,
            "remote_port": remote_port,
            "proto": proto,
            "imported_at": now_iso_local(),
            "last_used_at": None,
        }
        profiles[profile_id] = Profile(
            id=profile_id, name=base_name, provider=prov, path=str(dest_path), sha256=h,
            remote_host=remote_host, remote_port=remote_port, proto=proto, imported_at=now_iso_local(),
        )
        hashes_existing[h] = profile_id
        imported += 1

    save_index(index)
    console.print(
        f"\n[green]Importadas:[/green] {imported} | "
        f"[yellow]Saltadas:[/yellow] {skipped} | "
        f"[magenta]Reemplazadas:[/magenta] {replaced_count}"
    )


@app.command("list")
def list_profiles():
    ensure_dirs()
    index = load_index()
    profiles = get_profiles(index)

    if not profiles:
        console.print("[yellow]No hay VPNs importadas. Usa: vpn-manager import[/yellow]")
        raise typer.Exit(0)

    table = Table(title="VPNs (vpn-manager)")
    table.add_column("ID", style="dim")
    table.add_column("Proveedor")
    table.add_column("Nombre")
    table.add_column("Remote")
    table.add_column("Importada")
    table.add_column("Último uso")

    for pid, p in sorted(profiles.items(), key=lambda x: (x[1].provider, x[1].name)):
        remote = "-"
        if p.remote_host:
            remote = p.remote_host + (f":{p.remote_port}" if p.remote_port else "")
        table.add_row(
            pid, p.provider, p.name, remote,
            (p.imported_at or "-").split("T")[0],
            (p.last_used_at or "-").split("T")[0] if p.last_used_at else "-",
        )
    console.print(table)


@app.command()
def connect(profile: Optional[str] = typer.Argument(None, help="ID exacto (proveedor:nombre) o nombre si es único")):
    ensure_dirs()
    index = load_index()
    profiles = get_profiles(index)
    if not profiles:
        console.print("[yellow]No hay VPNs importadas. Usa: vpn-manager import[/yellow]")
        raise typer.Exit(1)

    selected: Optional[Profile] = None
    if profile:
        if profile in profiles:
            selected = profiles[profile]
        else:
            matches = [p for p in profiles.values() if p.name == profile]
            if len(matches) == 1:
                selected = matches[0]
            elif len(matches) > 1:
                console.print("[yellow]Nombre duplicado. Usa el ID completo (proveedor:nombre).[/yellow]")
                raise typer.Exit(2)

    if not selected:
        selected = choose_profile_interactive(profiles)

    vpn_path = Path(selected.path)
    if not vpn_path.exists():
        console.print(f"[red]No existe:[/red] {vpn_path}")
        raise typer.Exit(1)

    active = read_active()
    if active and active.get("pid"):
        pid = int(active["pid"])
        if is_process_alive(pid):
            if not Confirm.ask("Ya hay una VPN activa por openvpn. ¿Desconectarla primero?", default=True):
                raise typer.Exit(0)
            disconnect()

    console.print(f"[cyan]Conectando[/cyan] a {selected.provider}:{selected.name} ...")
    try:
        pid, pidfile, logfile = start_openvpn(vpn_path)
    except RuntimeError:
        console.print("[red]Falló openvpn.[/red] Revisa sudo / archivo .ovpn.")
        raise typer.Exit(1)

    write_active({
        "backend": "openvpn",
        "profile_id": selected.id,
        "provider": selected.provider,
        "name": selected.name,
        "pid": pid,
        "pidfile": str(pidfile),
        "logfile": str(logfile),
        "started_at": now_iso_local(),
    })

    index["profiles"][selected.id]["last_used_at"] = now_iso_local()
    save_index(index)

    tuns = wait_for_tun(3.0)
    console.print(f"[green]OK[/green] PID={pid} | alive: {'yes' if is_process_alive(pid) else 'no'}")
    console.print(f"Interfaces: {', '.join(tuns) if tuns else '(aún no detectadas)'}")
    console.print(f"[dim]Log:[/dim] {logfile}")


@app.command()
def disconnect():
    ensure_dirs()
    active = read_active()
    if not active:
        console.print("[yellow]No hay estado activo.[/yellow]")
        raise typer.Exit(0)

    pid = int(active.get("pid", 0))
    if pid and is_process_alive(pid):
        console.print(f"[cyan]Desconectando[/cyan] PID={pid} ...")
        stop_openvpn(pid)

    clear_active()

    if not any_openvpn_running():
        try_bring_down_tun0()

    console.print("[green]OK[/green] desconectado.")


@app.command()
def status():
    ensure_dirs()
    active = read_active()
    tuns = detect_tun_interfaces()

    if active and active.get("backend") == "openvpn":
        pid = int(active.get("pid", 0))
        alive = bool(pid) and is_process_alive(pid)
        console.print(f"VPN activa (openvpn): [bold]{active.get('provider')}:{active.get('name')}[/bold]")
        console.print(f"PID: {pid} | alive: {'yes' if alive else 'no'}")
        console.print(f"Interfaces: {', '.join(tuns) if tuns else '-'}")
        console.print(f"Log: {active.get('logfile')}")
    else:
        console.print("VPN activa: -")
        console.print(f"Interfaces: {', '.join(tuns) if tuns else '-'}")


@app.command()
def remove(profile_id: str = typer.Argument(..., help="ID exacto, ej: hackthebox:academy-regular")):
    ensure_dirs()
    index = load_index()
    profiles = get_profiles(index)
    if profile_id not in profiles:
        console.print("[red]No existe ese ID.[/red] Usa: vpn-manager list")
        raise typer.Exit(2)

    p = profiles[profile_id]
    if Confirm.ask(f"¿Eliminar {p.provider}:{p.name}?", default=False):
        Path(p.path).unlink(missing_ok=True)
        index["profiles"].pop(profile_id, None)
        save_index(index)
        console.print("[green]OK[/green] eliminado.")