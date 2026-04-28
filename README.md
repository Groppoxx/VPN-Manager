# vpnbox

Gestor simple de perfiles OpenVPN para laboratorios como Hack The Box,
TryHackMe y entornos propios.

La idea es evitar tener archivos `.ovpn` sueltos en `Downloads` y no escribir
`sudo openvpn archivo.ovpn` manualmente cada vez.

## Requisitos

- Linux
- Python 3.11 o superior
- `openvpn`
- `pipx` recomendado para instalar la herramienta aislada
- un usuario con permisos de `sudo`

Instala esos paquetes con el gestor de paquetes de tu distribucion.

Ejemplo en distribuciones basadas en Debian:

```bash
sudo apt update
sudo apt install -y openvpn python3 python3-pip pipx
```

## Instalacion

Desde la carpeta del proyecto:

```bash
pipx install .
```

Si ya habias instalado `vpnbox` antes en modo editable con `pipx install -e .`,
reinstala de forma limpia:

```bash
pipx uninstall vpnbox
pipx install .
```

Si `vpnbox` no aparece como comando, ejecuta:

```bash
python3 -m pipx ensurepath
```

Cierra y abre la terminal.

## Uso rapido

Agregar una VPN desde una ruta especifica:

```bash
vpnbox add ~/Downloads/lab.ovpn
```

Agregar todas las VPNs de `Downloads` y `Documents`:

```bash
vpnbox add
```

Ver perfiles guardados:

```bash
vpnbox ls
```

Conectar de forma interactiva:

```bash
vpnbox up
```

Conectar por nombre o ID:

```bash
vpnbox up academy-regular
vpnbox up hackthebox:academy-regular
```

Ver estado:

```bash
vpnbox st
```

Ver logs de OpenVPN:

```bash
vpnbox logs
vpnbox logs -f
```

Desconectar:

```bash
vpnbox down
```

Renombrar un perfil:

```bash
vpnbox rename hackthebox:academy-regular academy
```

Eliminar un perfil:

```bash
vpnbox rm hackthebox:academy-regular
```

## Comandos

`vpnbox --help` muestra los comandos simples:

| Comando | Uso |
| --- | --- |
| `vpnbox add` | Agrega perfiles `.ovpn` desde archivos o carpetas. Alias oculto: `import`. |
| `vpnbox ls` | Lista las VPNs importadas. Alias oculto: `list`. |
| `vpnbox up` | Conecta una VPN. Alias oculto: `connect`. |
| `vpnbox down` | Desconecta la VPN activa. Alias oculto: `disconnect`. |
| `vpnbox st` | Muestra el estado actual. Alias oculto: `status`. |
| `vpnbox logs` | Muestra el log de OpenVPN. |
| `vpnbox rename` | Renombra un perfil importado. |
| `vpnbox rm` | Elimina un perfil importado. Alias oculto: `remove`. |

Ayuda completa:

```bash
vpnbox --help
vpnbox add --help
```

## Como organiza los archivos

Los perfiles se guardan en:

```text
~/.local/share/vpnbox/vpns/
```

Separados por proveedor:

```text
hackthebox/
tryhackme/
custom/
```

El estado y los logs se guardan en:

```text
~/.local/state/vpnbox/
```

## Notas

- Por defecto, `add` mueve los `.ovpn` al almacenamiento de `vpnbox`.
- Usa `--copy` si quieres conservar el archivo original.
- Detecta duplicados por SHA-256.
- Si encuentra el mismo nombre con contenido distinto, reemplaza el perfil y crea backup.
- Al importar, elimina `persist-key` porque OpenVPN moderno lo ignora.
- `--dry-run` solo simula la importacion: muestra que haria, pero no mueve archivos ni cambia el indice.
- `logs -f` deja el log abierto en vivo, util cuando una VPN no conecta o tarda en levantar `tun0`.
- `rename` cambia el nombre guardado, el ID y el nombre del archivo `.ovpn` dentro de `vpnbox`.

Ejemplos utiles:

```bash
vpnbox add ~/Downloads --copy
vpnbox add ~/Downloads/htb.ovpn --provider hackthebox
vpnbox add --dry-run
vpnbox logs -n 120
vpnbox rename hackthebox:academy-regular academy
```

## Desinstalar

```bash
pipx uninstall vpnbox
```

Los perfiles quedan guardados en `~/.local/share/vpnbox/`. Borralos manualmente
solo si ya no los necesitas.

## Aviso

Usa esta herramienta solo con VPNs y laboratorios donde tengas autorizacion.
