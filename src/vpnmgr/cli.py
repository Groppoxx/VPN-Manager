from __future__ import annotations

import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.prompt import Confirm, Prompt
from rich.table import Table

from .config import DEFAULT_SOURCES, PROVIDERS, STATE_DIR, VPNS_DIR, ensure_dirs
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

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Gestor simple de perfiles OpenVPN para HTB, THM y laboratorios propios.",
)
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


@app.command("add", help="Agrega perfiles .ovpn desde archivos o carpetas.")
@app.command("import", help="Importa perfiles .ovpn desde archivos o carpetas.")
def import_vpns(
    paths: Optional[List[Path]] = typer.Argument(None, help="Archivos .ovpn o carpetas a importar."),
    source: Optional[List[Path]] = typer.Option(None, "--source", "-s", help="Archivo/carpeta fuente. Repite -s varias veces."),
    provider: Optional[str] = typer.Option(None, "--provider", "-p", help="Forzar proveedor: hackthebox|tryhackme|custom."),
    move: bool = typer.Option(True, "--move/--copy", help="Mover o copiar (default: mover)."),
    replace: bool = typer.Option(True, "--replace/--no-replace", help="Reemplazar si mismo nombre pero distinto contenido."),
    backup: bool = typer.Option(True, "--backup/--no-backup", help="Si reemplaza, guarda .bak.<timestamp>."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Simula sin tocar archivos."),
    sanitize: bool = typer.Option(True, "--sanitize/--no-sanitize", help="Quita persist-key (deprecado)."),
    disable_compression: bool = typer.Option(False, "--disable-compression", help="Hardening: quita compresión (puede romper compatibilidad)."),
):
    ensure_dirs()
    sources = []
    if paths:
        sources.extend(paths)
    if source:
        sources.extend(source)
    if not sources:
        sources = DEFAULT_SOURCES

    if provider and provider not in PROVIDERS:
        console.print(f"[red]Proveedor inválido[/red]. Usa: {', '.join(PROVIDERS)}")
        raise typer.Exit(2)

    candidates = list_ovpn_files(sources)
    if not candidates:
        console.print("[yellow]No encontré archivos .ovpn en las rutas dadas.[/yellow]")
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
        replacing_existing_profile = False

        if dest_path.exists():
            old_hash = sha256_bytes(dest_path.read_bytes())
            if old_hash == h:
                skipped += 1
                continue

            if not replace:
                i = 2
                while (dest_dir / f"{base_name}-{i}.ovpn").exists():
                    i += 1
                base_name = f"{base_name}-{i}"
                dest_path = dest_dir / f"{base_name}.ovpn"
            else:
                replacing_existing_profile = True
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
        if profile_id in profiles and not replacing_existing_profile:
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

            imported_at = now_iso_local()
            index.setdefault("profiles", {})[profile_id] = {
                "name": base_name,
                "provider": prov,
                "path": str(dest_path),
                "sha256": h,
                "remote_host": remote_host,
                "remote_port": remote_port,
                "proto": proto,
                "imported_at": imported_at,
                "last_used_at": None,
            }
            profiles[profile_id] = Profile(
                id=profile_id, name=base_name, provider=prov, path=str(dest_path), sha256=h,
                remote_host=remote_host, remote_port=remote_port, proto=proto, imported_at=imported_at,
            )
        hashes_existing[h] = profile_id
        imported += 1

    if not dry_run:
        save_index(index)
    imported_label = "Se importarían" if dry_run else "Importadas"
    replaced_label = "Se reemplazarían" if dry_run else "Reemplazadas"
    console.print(
        f"\n[green]{imported_label}:[/green] {imported} | "
        f"[yellow]Saltadas:[/yellow] {skipped} | "
        f"[magenta]{replaced_label}:[/magenta] {replaced_count}"
    )


@app.command("ls", help="Lista las VPNs importadas.")
@app.command("list", help="Lista las VPNs importadas.")
def list_profiles():
    ensure_dirs()
    index = load_index()
    profiles = get_profiles(index)

    if not profiles:
        console.print("[yellow]No hay VPNs importadas. Usa: vpnbox add[/yellow]")
        raise typer.Exit(0)

    table = Table(title="VPNs (vpnbox)")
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


@app.command("up", help="Conecta una VPN.")
@app.command("connect", help="Conecta una VPN.")
def connect(profile: Optional[str] = typer.Argument(None, help="ID exacto (proveedor:nombre) o nombre si es único")):
    ensure_dirs()
    index = load_index()
    profiles = get_profiles(index)
    if not profiles:
        console.print("[yellow]No hay VPNs importadas. Usa: vpnbox add[/yellow]")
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


@app.command("down", help="Desconecta la VPN activa.")
@app.command("disconnect", help="Desconecta la VPN activa.")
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


@app.command("st", help="Muestra el estado actual.")
@app.command("status", help="Muestra el estado actual.")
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


@app.command("logs", help="Muestra el log de OpenVPN.")
def logs(
    lines: int = typer.Option(80, "--lines", "-n", min=1, help="Cantidad de líneas a mostrar."),
    follow: bool = typer.Option(False, "--follow", "-f", help="Seguir el log en vivo."),
):
    ensure_dirs()
    active = read_active()
    logfile = Path(active["logfile"]) if active and active.get("logfile") else STATE_DIR / "openvpn.log"

    if not logfile.exists():
        console.print("[yellow]Aún no hay logs de OpenVPN.[/yellow]")
        console.print("[dim]Conecta una VPN primero con: vpnbox up[/dim]")
        raise typer.Exit(0)

    if follow:
        subprocess.run(["tail", "-n", str(lines), "-f", str(logfile)], check=False)
        return

    try:
        content = logfile.read_text(encoding="utf-8", errors="ignore").splitlines()
    except PermissionError:
        console.print(f"[red]No puedo leer el log sin permisos:[/red] {logfile}")
        console.print(f"[dim]Prueba con: sudo tail -n {lines} {logfile}[/dim]")
        raise typer.Exit(1)

    for line in content[-lines:]:
        console.print(line, markup=False)


@app.command("rename", help="Renombra un perfil importado.")
def rename_profile(
    profile_id: str = typer.Argument(..., help="ID exacto, ej: hackthebox:academy-regular"),
    new_name: str = typer.Argument(..., help="Nuevo nombre del perfil."),
):
    ensure_dirs()
    index = load_index()
    profiles = get_profiles(index)

    if profile_id not in profiles:
        console.print("[red]No existe ese ID.[/red] Usa: vpnbox ls")
        raise typer.Exit(2)

    clean_name = safe_name(new_name)
    if not clean_name:
        console.print("[red]Nombre inválido.[/red]")
        raise typer.Exit(2)

    profile = profiles[profile_id]
    new_id = f"{profile.provider}:{clean_name}"
    if new_id != profile_id and new_id in profiles:
        console.print(f"[red]Ya existe:[/red] {new_id}")
        raise typer.Exit(2)

    old_path = Path(profile.path)
    if not old_path.exists():
        console.print(f"[red]No existe el archivo del perfil:[/red] {old_path}")
        raise typer.Exit(1)

    new_path = old_path.with_name(f"{clean_name}.ovpn")
    if new_path != old_path and new_path.exists():
        console.print(f"[red]Ya existe ese archivo:[/red] {new_path}")
        raise typer.Exit(2)

    if new_id == profile_id and new_path == old_path:
        console.print("[yellow]El perfil ya tiene ese nombre.[/yellow]")
        raise typer.Exit(0)

    old_path.rename(new_path)

    data = index.setdefault("profiles", {}).pop(profile_id)
    data["name"] = clean_name
    data["path"] = str(new_path)
    index["profiles"][new_id] = data
    save_index(index)

    active = read_active()
    if active and active.get("profile_id") == profile_id:
        active["profile_id"] = new_id
        active["name"] = clean_name
        write_active(active)

    console.print(f"[green]OK[/green] {profile_id} -> {new_id}")


@app.command("rm", help="Elimina un perfil importado.")
@app.command("remove", help="Elimina un perfil importado.")
def remove(profile_id: str = typer.Argument(..., help="ID exacto, ej: hackthebox:academy-regular")):
    ensure_dirs()
    index = load_index()
    profiles = get_profiles(index)
    if profile_id not in profiles:
        console.print("[red]No existe ese ID.[/red] Usa: vpnbox ls")
        raise typer.Exit(2)

    p = profiles[profile_id]
    if Confirm.ask(f"¿Eliminar {p.provider}:{p.name}?", default=False):
        Path(p.path).unlink(missing_ok=True)
        index["profiles"].pop(profile_id, None)
        save_index(index)
        console.print("[green]OK[/green] eliminado.")
