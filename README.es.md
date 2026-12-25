<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/SaviaOS/.github/main/assets/savia-banner-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/SaviaOS/.github/main/assets/savia-banner-light.svg" />
    <img alt="Savia" src="https://raw.githubusercontent.com/SaviaOS/.github/main/assets/savia-banner-light.svg" width="100%" />
  </picture>
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.pt-BR.md">Português (Brasil)</a> · <strong>Español</strong>
</p>

<p align="center">
  <strong>Savia</strong> — una distribución Linux limpia, acogedora y AI-first construida sobre <strong>Debian 13 (Trixie)</strong>.
</p>

<p align="center">
  <a href="https://github.com/SaviaOS/saviaOS/releases/latest"><img alt="Última Release" src="https://img.shields.io/github/v/release/SaviaOS/saviaOS?color=E55935&label=SaviaOS&style=flat-square" /></a>
  <a href="https://github.com/SaviaOS/saviaOS/actions/workflows/release.yml"><img alt="Pipeline de Release" src="https://img.shields.io/github/actions/workflow/status/SaviaOS/saviaOS/release.yml?label=Release%20CI&style=flat-square" /></a>
</p>

---

## Descarga de la Imagen (Releases Oficiales)

Descarga siempre la versión más reciente directamente en [**GitHub Releases (`latest`)**](https://github.com/SaviaOS/saviaOS/releases/latest):

| Arquitectura | Dónde usar | Archivos en la Release |
| :--- | :--- | :--- |
| **Intel / AMD (`x86_64`)** | PCs y portátiles Intel / AMD (UEFI y Legacy BIOS), VirtualBox, VMware, Proxmox | `saviaos-vX.Y.Z-intel-x86_64.iso` + `saviaos-update-vX.Y.Z-amd64.tar.gz` |
| **ARM64 (`aarch64`)** | Mac Apple Silicon (UTM / QEMU), VMs y equipos ARM64 (UEFI) | `saviaos-vX.Y.Z-arm64.iso` + `saviaos-update-vX.Y.Z-arm64.tar.gz` |

> También hay una release dedicada **Intel / x86_64** disponible en [`v0.1.0-intel`](https://github.com/SaviaOS/saviaOS/releases/tag/v0.1.0-intel).
> ¿Quieres unirte a la malla P2P o usar el Chat desde **macOS o Windows** sin instalar Linux? Usa [**Savia Companion**](https://github.com/SaviaOS/savia-companion).

Verifica la integridad con el archivo `SHA256SUMS.txt` incluido en la release:

```bash
sha256sum -c --ignore-missing SHA256SUMS.txt
```

---

## Versionado y Actualizaciones Automáticas (OTA)

**SaviaOS** utiliza **SemVer** (`VERSION` + `Cargo.toml` + etiquetas `vX.Y.Z` en GitHub) con pipeline automatizado en [`.github/workflows/release.yml`](.github/workflows/release.yml), notas categorizadas en [`.github/release.yml`](.github/release.yml) y el actualizador nativo [`savia-update`](os/installer/savia-update):

- **Publicar una nueva versión con 1 comando (dispara CI + OTA + ISOs automáticamente):**
  ```bash
  bash scripts/release.sh 0.1.2
  ```
  GitHub Actions ejecuta las pruebas, genera los paquetes ligeros **OTA (`~3 MB`, `amd64` y `arm64`)**, construye las **ISOs completas (`intel-x86_64` y `arm64`)**, calcula `SHA256SUMS.txt` y publica la Release automáticamente con changelog.
- **En el sistema operativo instalado (actualización automática):**
  - El temporizador `saviaos-updater.timer` (`systemd`) comprueba nuevas releases cada 6 horas, exige validación **SHA-256**, crea un respaldo en `/var/lib/saviaos/backups/` y aplica la actualización en segundo plano (con recarga suave sin cerrar tu sesión).
  - Se controla desde **Ajustes → Sistema** o por terminal:
    ```bash
    savia-update status        # muestra la versión actual y el último check
    savia-update check         # consulta la última Release en GitHub
    sudo savia-update apply    # descarga, valida SHA-256 y actualiza ahora
    sudo savia-update rollback # vuelve al instante a la versión anterior
    ```

---

## Cómo instalar

### En un PC o Portátil real (`saviaos-vX.Y.Z-intel-x86_64.iso`)
1. Graba la ISO en una memoria USB (4 GB+) usando **BalenaEtcher**, **Rufus** (modo DD/ISO), **Ventoy** o `dd`:
   ```bash
   sudo dd if=saviaos-vX.Y.Z-intel-x86_64.iso of=/dev/sdX bs=4M status=progress oflag=sync
   ```
2. Arranca desde la memoria USB (UEFI o Legacy BIOS; si es necesario, desactiva *Secure Boot* en el BIOS).
3. En el menú GRUB, selecciona **`Instalar SaviaOS X.Y.Z (PC / Notebook - Escolher Disco e Wi-Fi)`**:
   - Permite elegir red **Wi-Fi/Ethernet**, crear tu **usuario/contraseña** y elegir el **disco/partición** con seguridad (no borra discos sin confirmación).
   - Si la pantalla parpadea o queda en negro en alguna GPU antigua o NVIDIA, usa **`Modo Seguro Video nomodeset`**.
4. Al finalizar y reiniciar, el equipo entra directo al escritorio Wayland de **Savia**.

> **Requisito durante la instalación:** conexión a internet (Wi-Fi o cable), ya que el instalador descarga paquetes actualizados de Debian 13 + firmware `non-free-firmware` (microcode Intel/AMD, `iwlwifi`, audio SOF, Vulkan/VA-API) + el entorno Wayland.

### En VM (UTM en Mac Apple Silicon, VirtualBox, QEMU)
- Selecciona `saviaos-vX.Y.Z-arm64.iso` (Mac Apple Silicon) o `saviaos-vX.Y.Z-intel-x86_64.iso` (x86_64).
- En GRUB puedes usar **`Instalar SaviaOS X.Y.Z (Automatico - VM / Disco Dedicado)`** para una instalación 100% desatendida (cuenta por defecto: `savia` / contraseña `savia`, modificable libremente tras el arranque).

---

## Qué incluye Savia 0.1

- **Base limpia Debian 13 Minimal:** cero Snap, audio **PipeWire**, aislamiento con **Bubblewrap** y **Podman**, soporte para **Flatpak (Flathub)** y **NetworkManager** + firmware de hardware real.
- **Escritorio Wayland (`labwc`) con identidad Terracota:** barra superior nativa, Dock, Launchpad en cuadrícula, cambio de tema **Oscuro / Claro** en vivo y fondos exclusivos (*Terracota Dusk* y *Alabaster Dawn*).
- **Chat de Savia y Cerebro Híbrido:** formato Markdown editorial con resaltado de sintaxis, **Ollama** local + **Mesh** para nodos remotos (con token de clúster y selección por RTT) + integración nativa para CLIs oficiales (`@antigravity`, `@codex`, `@claude`).
- **Documentos y Productividad:** **Savia Docs** (lector/editor local de Markdown, hojas `.csv` editables, código y vista previa/exportación `.docx` vía `pandoc`), **Evince** (PDF) y Web Apps dedicadas de **Google Docs** y **Google Sheets**.

---

## Compilar tus propias ISOs desde el código fuente

Requiere Docker (funciona en macOS Apple Silicon y Linux):

```bash
# Genera saviaos-vX.Y.Z-intel-x86_64.iso y saviaos-vX.Y.Z-arm64.iso + SHA256SUMS.txt
bash os/installer/build-iso.sh all

# O individualmente:
bash os/installer/build-iso.sh amd64
bash os/installer/build-iso.sh arm64
```

Para levantar solo un **nodo Mesh en Docker** en un VPS:

```bash
cd os/docker
cp .env.example .env 2>/dev/null || echo "SAVIAOS_CLUSTER_TOKEN=$(openssl rand -hex 24)" > .env
docker compose up -d --build
```

---

## Documentación

| Documento | Español | English | Português (Brasil) |
| :--- | :--- | :--- | :--- |
| **Arquitectura técnica (RFC-001)** | [`docs/es/RFC-001-architecture.md`](docs/es/RFC-001-architecture.md) | [`docs/RFC-001-architecture.md`](docs/RFC-001-architecture.md) | [`docs/pt-BR/RFC-001-architecture.md`](docs/pt-BR/RFC-001-architecture.md) |
| **Visión general de componentes** | [`docs/es/OVERVIEW.md`](docs/es/OVERVIEW.md) | [`docs/OVERVIEW.md`](docs/OVERVIEW.md) | [`docs/pt-BR/OVERVIEW.md`](docs/pt-BR/OVERVIEW.md) |
| **Identidad visual Terracota** | [`BRAND.es.md`](https://github.com/SaviaOS/.github/blob/main/BRAND.es.md) | [`SaviaOS/.github/BRAND.md`](https://github.com/SaviaOS/.github/blob/main/BRAND.md) | [`BRAND.pt-BR.md`](https://github.com/SaviaOS/.github/blob/main/BRAND.pt-BR.md) |
