<p align="center">
  <strong>English</strong> · <a href="pt-BR/OVERVIEW.md">Português (Brasil)</a> · <a href="es/OVERVIEW.md">Español</a> · <a href="../README.md">README</a>
</p>

# SaviaOS — Project Overview

**SaviaOS** is an open-source, **AI-first** operating system built on **Debian 13 Minimal** (zero Snap, zero bloat), featuring a native Wayland desktop, an executive assistant capable of running real tasks on the system, an autonomous agent hub, and a live open-source model catalog — while keeping the true security and privilege boundary in the Linux kernel.

---

## 1. Value Proposition

1. **Native OS Executive Assistant:** talks naturally (text or voice), searches live data, and **executes real actions** on the machine — opening sites/apps/folders, creating and summarizing documents, controlling per-app volume, customizing the Dock, taking screenshots, and creating recurring agents.
2. **Everyday Agents & Automations with Human Approval:** background routines (starting with the **Topic-based Email Agent** over IMAP/SMTP, **Daily Digest**, and **Document Organizer**) that classify, summarize, and push editable drafts to an **Approval Queue** before any sensitive external action.
3. **Hybrid Brain & Global Open-Source Ecosystem:** runs locally for free via **Ollama** + **SaviaOS Mesh (P2P LAN/WireGuard)** with a selectable model catalog (**Qwen 3, Gemma 3, Llama 3.2, DeepSeek R1**), plus cloud API keys (**Gemini, OpenAI, Claude, OpenRouter**) and **3 native CLI slots** (`@antigravity`, `@codex`, `@claude`).
4. **Security in the OS, Never Only in the Prompt:** a **Tool Privileges & Execution** system in Settings (`Disabled` | `Approve` | `Automatic`), audit logging, deterministic blocking of destructive commands in Rust, and Linux sandbox isolation (`bubblewrap` + `systemd` hardening).

---

## 2. Layered Architecture

```mermaid
flowchart TD
    subgraph UI["Layer 4 — Wayland Desktop & Native Apps"]
        Topbar["savia-topbar (Menu Bar + SNI Tray + Quick Mixer)"]
        Dock["savia-dock (Glass Dock + Stack + XDG Trash)"]
        Launchpad["savia-launchpad (App Grid)"]
        HUD["savia-hud (GTK4 + WebKitGTK)"]
        Chat["savia-shell.html (Chat + Agents + Approvals)"]
        Files["savia-files.html (Finder-style SaviaOS Files)"]
        Settings["savia-settings.html (macOS-style Settings)"]
        Theme["savia-theme (Live Dark / Light via SIGUSR2)"]
        HUD --> Chat
        HUD --> Files
        HUD --> Settings
    end

    subgraph Bridge["Layer 3 — SaviaOS Local Bridge (port 7777)"]
        Server["savia-ui-server.py (ThreadingHTTPServer)"]
        Exec["Executive Task Engine + ACAO Protocol"]
        Agents["Agent Scheduler + IMAP/SMTP Email + Approval Queue"]
        Policy["Privilege Gate (permissions.json + audit.json)"]
        Audio["Per-App PipeWire Mixer (pw-dump + wpctl)"]
        Models["Live Model Catalog + Ollama Pull + SaviaOS Mesh UDP 7789"]
        Server --> Policy
        Policy --> Exec
        Policy --> Agents
        Server --> Audio
        Server --> Models
    end

    subgraph Core["Layer 2 — SaviaOS Core (Rust) & Linux Isolation"]
        RustCore["saviaos CLI / Router / Sandbox (main.rs, router.rs, sandbox.rs)"]
        Kernel["Linux Sandbox: bubblewrap (bwrap) + systemd hardening + Polkit"]
        RustCore --> Kernel
    end

    subgraph Base["Layer 1 — Debian 13 Minimal Base (ARM64 / AMD64)"]
        OS["Debian Trixie + labwc (Wayland) + PipeWire + Podman + WireGuard + Chromium + ArtCraft"]
    end

    UI <--> Bridge
    Bridge --> Core
    Bridge --> OS
    Core --> OS
```

---

## 3. Repository Components

| Layer | Files | Role |
| :--- | :--- | :--- |
| **Rust Core** | `src/main.rs`, `src/router.rs`, `src/sandbox.rs` | `saviaos` CLI (`doctor`, `ask`, `voice`, `check-skill`), hybrid router, destructive-command guard, `bwrap` wrapper, and skill manifest validator. |
| **Local Backend** | `os/installer/savia-ui-server.py` | Local HTTP server (`127.0.0.1:7777`): multi-provider conversational chat, OS action execution engine, agent scheduler, IMAP/SMTP, approval queue, privileges/auditing, SaviaOS Mesh P2P, Ollama model catalog, SaviaOS Files APIs, and per-app PipeWire mixer. |
| **Native Container** | `os/installer/savia-hud` | GTK4 + WebKitGTK window with 3 modes (`Chat`, `--settings=<tab>`, `--files=<path>`), voice (`--voice`), runs (`--run`), and live Dark/Light theme switching (`SIGUSR2`). |
| **Interfaces** | `os/installer/savia-shell.html`, `savia-files.html`, `savia-settings.html` | Chat + Runs, macOS Finder-style SaviaOS Files (hidden directory bar by default + Quick Look + XDG Trash), and System Settings with Privileges, Model Catalog, P2P Knowledge, and per-app Sound. |
| **Wayland Desktop** | `os/installer/savia-topbar`, `savia-dock`, `savia-launchpad`, `savia-theme` | Top menu bar with SNI tray + quick audio mixer, glass Dock with Stack and Trash, grid Launchpad, and global Dark/Light theme switcher. |
| **Catalogs** | `os/installer/models-catalog.json`, `catalog/models.json` | Lightweight distro manifests for 1-click selection and download of open-source models (`qwen3:8b`, `gemma3:4b`, `qwen3:4b`, `llama3.2:3b`, `qwen3:1.7b`, `qwen2.5:1.5b`, `gemma3:12b`, `deepseek-r1:8b`). |
| **Build & Images** | `os/utm/build-utm.sh`, `os/installer/build-iso.sh`, `os/mkosi.conf`, `os/systemd/saviaosd.service` | UTM VM builder (`SaviaOS.utm` Debian 13 ARM64), automated bootable ISOs, and `mkosi` profiles (`personal` and `enterprise`). |

---

## 4. Security, Privileges & P2P Storage

- **Per-tool privileges (`~/.config/saviaos/permissions.json`):** each capability (Web Search, File Read/Write, Desktop Apps, Email Read/Send, Terminal, Containers) can be set to `Disabled`, `Approve`, or `Automatic`, logged to `~/.config/saviaos/audit.json`.
- **3 Data Layers (detailed in Section 4.3 of [`RFC-001-architecture.md`](RFC-001-architecture.md)):**
  1. **Local Private Vault (`~/.config/saviaos/`):** emails, credentials (`chmod 600`), conversations, and personal files — **0% shared over P2P**.
  2. **Open-Source Weights (`models-catalog.json`):** downloaded from open registries (Ollama / Hugging Face) or shared over SaviaOS Mesh on LAN/WireGuard.
  3. **Collective P2P Knowledge (`~/.local/share/saviaos/p2p-knowledge/`):** only public skills, playbooks, and LoRAs addressed by `sha256`, signed with Ed25519, and validated inside a sandbox (`saviaos check-skill`).

---

## 5. Running & Contributing

```bash
# 1. Rust core unit tests
cargo test
cargo run -- doctor

# 2. Build pre-installed UTM VM (ARM64)
bash os/utm/build-utm.sh

# 3. Build Debian Minimal via mkosi (Linux host)
mkosi -C os --profile=personal build
```

### Next Milestones
1. **Browser Agent (CDP/Playwright on Chromium):** assisted automation in logged-in tabs with dedicated permissions and human confirmation before submissions.
2. **1-click Host GPU / SaviaOS Mesh pairing:** run `qwen3:8b` / `gemma3:4b` with Metal/GPU acceleration.
3. **Rust `saviaosd` Daemon + Native MCP Server:** expose OS tools under a unified security policy to `@antigravity`, `@codex`, and `@claude`.
4. **Full P2P distribution of signed Skills (Ed25519)** + **Complete offline voice (`whisper.cpp` + `Piper`)**.
