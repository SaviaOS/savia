<p align="center">
  <a href="../OVERVIEW.md">English</a> · <a href="../pt-BR/OVERVIEW.md">Português (Brasil)</a> · <strong>Español</strong> · <a href="../../README.es.md">README</a>
</p>

# SaviaOS — Visión General del Proyecto

**SaviaOS** es un sistema operativo open-source **AI-first** construido sobre **Debian 13 Minimal** (cero Snap, cero bloat), con escritorio Wayland nativo, asistente ejecutivo capaz de ejecutar tareas reales en el sistema, centro de agentes autónomos y catálogo vivo de modelos open-source — manteniendo la frontera real de seguridad y privilegios en el kernel Linux.

---

## 1. Propuesta de Valor

1. **Asistente Ejecutivo Nativo del OS:** conversa naturalmente (texto o voz), busca datos en vivo y **ejecuta acciones reales** en el equipo — abrir sitios/apps/carpetas, crear y resumir documentos, controlar volumen por programa, ajustar el Dock, capturar pantalla y crear agentes recurrentes.
2. **Agentes y Automatizaciones Diarias con Aprobación Humana:** rutinas en segundo plano (empezando por el **Agente de Correo por Temas** vía IMAP/SMTP, **Resumen Diario** y **Organizador de Documentos**) que clasifican, resumen y envían borradores editables a una **Cola de Aprobaciones** antes de cualquier acción externa sensible.
3. **Cerebro Híbrido y Open-Source Global:** corre localmente gratis vía **Ollama** + **SaviaOS Mesh (P2P LAN/WireGuard)** con catálogo seleccionable de modelos (**Qwen 3, Gemma 3, Llama 3.2, DeepSeek R1**), además de aceptar claves API en la nube (**Gemini, OpenAI, Claude, OpenRouter**) y los **3 slots nativos CLI** (`@antigravity`, `@codex`, `@claude`).
4. **Seguridad en el OS, nunca solo en el prompt:** sistema de **Privilegios y Ejecución de Herramientas** en Ajustes (`Desactivado` | `Aprobar` | `Automático`), registro de auditoría, bloqueo determinista de comandos destructivos en Rust y aislamiento en sandbox Linux (`bubblewrap` + hardening `systemd`).

---

## 2. Arquitectura en Capas

```mermaid
flowchart TD
    subgraph UI["Capa 4 — Escritorio Wayland y Apps Nativas"]
        Topbar["savia-topbar (Barra de Menú + Tray SNI + Mezclador Rápido)"]
        Dock["savia-dock (Dock Glass + Stack + Papelera XDG)"]
        Launchpad["savia-launchpad (Cuadrícula de Apps)"]
        HUD["savia-hud (GTK4 + WebKitGTK)"]
        Chat["savia-shell.html (Chat + Agentes + Aprobaciones)"]
        Files["savia-files.html (SaviaOS Archivos estilo Finder)"]
        Settings["savia-settings.html (Ajustes estilo macOS)"]
        Theme["savia-theme (Oscuro / Claro en vivo vía SIGUSR2)"]
        HUD --> Chat
        HUD --> Files
        HUD --> Settings
    end

    subgraph Bridge["Capa 3 — SaviaOS Local Bridge (puerto 7777)"]
        Server["savia-ui-server.py (ThreadingHTTPServer)"]
        Exec["Motor Ejecutivo de Tareas + Protocolo ACAO"]
        Agents["Programador de Agentes + Correo IMAP/SMTP + Cola de Aprobaciones"]
        Policy["Puerta de Privilegios (permissions.json + audit.json)"]
        Audio["Mezclador PipeWire por Programa (pw-dump + wpctl)"]
        Models["Catálogo Vivo de Modelos + Pull Ollama + SaviaOS Mesh UDP 7789"]
        Server --> Policy
        Policy --> Exec
        Policy --> Agents
        Server --> Audio
        Server --> Models
    end

    subgraph Core["Capa 2 — SaviaOS Core (Rust) y Aislamiento Linux"]
        RustCore["saviaos CLI / Router / Sandbox (main.rs, router.rs, sandbox.rs)"]
        Kernel["Sandbox Linux: bubblewrap (bwrap) + hardening systemd + Polkit"]
        RustCore --> Kernel
    end

    subgraph Base["Capa 1 — Base Debian 13 Minimal (ARM64 / AMD64)"]
        OS["Debian Trixie + labwc (Wayland) + PipeWire + Podman + WireGuard + Chromium + ArtCraft"]
    end

    UI <--> Bridge
    Bridge --> Core
    Bridge --> OS
    Core --> OS
```

---

## 3. Componentes del Repositorio

| Capa | Archivos | Rol |
| :--- | :--- | :--- |
| **Core Rust** | `src/main.rs`, `src/router.rs`, `src/sandbox.rs` | CLI `saviaos` (`doctor`, `ask`, `voice`, `check-skill`), enrutador híbrido, bloqueo contra comandos destructivos, wrapper `bwrap` y validador de manifiestos de skills. |
| **Backend Local** | `os/installer/savia-ui-server.py` | Servidor HTTP local (`127.0.0.1:7777`): chat conversacional multi-proveedor, motor ejecutivo de acciones del OS, programador de agentes, IMAP/SMTP, cola de aprobaciones, privilegios/auditoría, SaviaOS Mesh P2P, catálogo de modelos Ollama, APIs de SaviaOS Archivos y mezclador PipeWire por programa. |
| **Contenedor Nativo** | `os/installer/savia-hud` | Ventana GTK4 + WebKitGTK con 3 modos (`Chat`, `--settings=<pestaña>`, `--files=<ruta>`), voz (`--voice`), ejecuciones (`--run`) y tema oscuro/claro en vivo (`SIGUSR2`). |
| **Interfaces** | `os/installer/savia-shell.html`, `savia-files.html`, `savia-settings.html` | Chat + Ejecuciones, SaviaOS Archivos estilo macOS Finder (barra de directorios oculta por defecto + Quick Look + Papelera XDG) y Ajustes del Sistema con Privilegios, Catálogo de Modelos, Conocimiento P2P y Sonido por programa. |
| **Escritorio Wayland** | `os/installer/savia-topbar`, `savia-dock`, `savia-launchpad`, `savia-theme` | Barra superior con tray SNI + mezclador rápido de audio, Dock glass con Stack y Papelera, Launchpad en cuadrícula y selector global de tema Oscuro/Claro. |
| **Catálogos** | `os/installer/models-catalog.json`, `catalog/models.json` | Manifiestos ligeros de la distro para selección y descarga en 1 clic de modelos open-source (`qwen3:8b`, `gemma3:4b`, `qwen3:4b`, `llama3.2:3b`, `qwen3:1.7b`, `qwen2.5:1.5b`, `gemma3:12b`, `deepseek-r1:8b`). |
| **Build e Imágenes** | `os/utm/build-utm.sh`, `os/installer/build-iso.sh`, `os/mkosi.conf`, `os/systemd/saviaosd.service` | Build de la VM UTM (`SaviaOS.utm` Debian 13 ARM64), ISOs arrancables automatizadas y perfiles `mkosi` (`personal` y `enterprise`). |

---

## 4. Seguridad, Privilegios y Almacenamiento P2P

- **Privilegios por herramienta (`~/.config/saviaos/permissions.json`):** cada capacidad (Búsqueda Web, Lectura/Escritura de Archivos, Apps de Escritorio, Lectura/Envío de Correos, Terminal, Contenedores) puede configurarse en `Desactivado`, `Aprobar` o `Automático`, con registro en `~/.config/saviaos/audit.json`.
- **3 Capas de Datos (detalladas en la Sección 4.3 de [`RFC-001-architecture.md`](RFC-001-architecture.md)):**
  1. **Bóveda Privada Local (`~/.config/saviaos/`):** correos, credenciales (`chmod 600`), conversaciones y archivos personales — **0% compartido en el P2P**.
  2. **Pesos Open-Source (`models-catalog.json`):** descargados desde registros abiertos (Ollama / Hugging Face) o compartidos vía SaviaOS Mesh en LAN/WireGuard.
  3. **Conocimiento Colectivo P2P (`~/.local/share/saviaos/p2p-knowledge/`):** solo skills, playbooks y LoRAs públicos direccionados por `sha256`, firmados con Ed25519 y validados en sandbox (`saviaos check-skill`).

---

## 5. Cómo Ejecutar y Contribuir

```bash
# 1. Pruebas unitarias del núcleo Rust
cargo test
cargo run -- doctor

# 2. Build de la VM preinstalada para UTM (ARM64)
bash os/utm/build-utm.sh

# 3. Build Debian Minimal vía mkosi (host Linux)
mkosi -C os --profile=personal build
```

### Próximos Hitos
1. **Browser Agent (CDP/Playwright en Chromium):** automatización asistida en pestañas autenticadas con permiso dedicado y confirmación humana antes de envíos.
2. **Emparejamiento en 1 clic con GPU del Host / SaviaOS Mesh:** ejecutar `qwen3:8b` / `gemma3:4b` con aceleración Metal/GPU.
3. **Daemon Rust `saviaosd` + Servidor MCP nativo:** exponer las herramientas del OS con política uniforme para `@antigravity`, `@codex` y `@claude`.
4. **Distribución P2P real de Skills firmadas (Ed25519)** + **Voz offline completa (`whisper.cpp` + `Piper`)**.
