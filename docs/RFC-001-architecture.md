<p align="center">
  <strong>English</strong> · <a href="pt-BR/RFC-001-architecture.md">Português (Brasil)</a> · <a href="es/RFC-001-architecture.md">Español</a> · <a href="../README.md">README</a>
</p>

# RFC-001: SaviaOS Architecture (v0.1)

- **Status:** Draft / v0.1
- **Initial focus:** Personal use (lightweight desktop + development + daily driver), with an `enterprise` profile selectable at image/install time.
- **Linux Base:** Debian Minimal (via `mkosi`, zero Snap, zero Ubuntu legacy).
- **Core:** Rust (`std`-first, lightweight daemon/shell + native Linux isolation).

---

## 1. Problem & Thesis

Traditional desktop operating systems were designed around dozens of isolated apps and manual menus. Conversely, trying to bolt proprietary AI onto an OS via web GUI scraping breaks against anti-bot defenses, violates Terms of Service, and exposes private data.

**SaviaOS** addresses this with an open architecture on two fronts:

1. **Minimal, clean Linux base:** reproducible Debian Minimal via `mkosi`, modern audio (`PipeWire`), lightweight Wayland, sandboxed apps via `Flatpak`, and dev environments via `Podman`/`Distrobox`.
2. **Hybrid Brain (1 Free Local Engine + 3 Native Frontier Slots):**
   - **Free Local Engine (default):** runs locally (`ollama` / `llama.cpp`), zero cost, offline, private — handles everyday OS workflows and improves via local memory + verified skills/playbooks + open-source network.
   - **3 Native Slots (BYO Official CLI):** first-class slots for **Antigravity (`agy`)**, **Codex (`codex`)**, and **Claude Code (`claude`)**. Users authenticate directly with the official CLIs they already use; the OS exposes MCPs and sandboxing under a uniform security policy.

---

## 2. Layered Architecture

```text
┌────────────────────────────────────────────────────────────────────┐
│ 4. Friendly Shell (Lightweight Wayland + Offline Text & Voice)     │
│    PipeWire → Silero VAD → whisper.cpp → Router → Piper/Kokoro     │
│    On-demand apps via Flatpak (Krita/GIMP/Photopea, Zed, Browser)  │
├────────────────────────────────────────────────────────────────────┤
│ 3. SaviaOS Core (Rust — saviaos / saviaosd)                        │
│    • Hybrid Router: Local Free | @antigravity | @codex | @claude   │
│    • Skill/Playbook Store (versioned & signed)                     │
│    • Policy Gate (Safe / NeedsApproval / Blocked)                  │
├────────────────────────────────────────────────────────────────────┤
│ 2. Native Linux Isolation (True Security Boundary)                 │
│    Per-role UID/GID, systemd hardening, namespaces, Landlock,      │
│    seccomp, Polkit (human confirmation on critical actions)        │
├────────────────────────────────────────────────────────────────────┤
│ 1. Debian Minimal Base (mkosi)                                     │
│    Linux LTS kernel, systemd, PipeWire, Wayland, Flatpak, Podman   │
│    Declarative profiles: personal (default) | enterprise           │
└────────────────────────────────────────────────────────────────────┘
```

---

## 3. Installation Profiles (`personal` vs `enterprise`)

The same repository builds both variants using `mkosi` profiles:

| Aspect | `personal` (v0.1 focus) | `enterprise` |
| :--- | :--- | :--- |
| **Goal** | Lightweight daily use, dev, and creation | Security, auditing, and fleet management |
| **Linux Roles** | Primary user + sandbox for AI execution | Role-based isolation (`UID/GID`, `Landlock`, `Polkit`, SSO) |
| **AI Network** | Local + **opt-in** open-source skills/LoRAs network | **Private mesh** restricted to corporate LAN/VPN (zero egress) |
| **Approvals** | Fast local confirmation for risky commands | Central policies + immutable audit log (`auditd`/journald) |

---

## 4. Hybrid Brain: Free Local Engine + 3 Native Slots

### 4.1 Routing Rules
1. **Explicit override:** prefixes `@antigravity` (`@agy`), `@codex`, `@claude`, or `@local` dispatch directly to the requested engine.
2. **Default (Local-First):** everyday OS commands, files, voice, summaries, and quick routines go to the **Free Local Engine** (zero cost, low latency, data stays on-device).
3. **Escalation to Frontier (optional):** complex tasks (e.g., architecture, large refactors, deep audits) can escalate to the user's configured slot — respecting each official CLI's terms of service authenticated locally.

### 4.2 How the Local Engine "Learns" Safely and Legally
Frontier providers prohibit using their outputs to distill/train competing model weights. Therefore, SaviaOS learning works through three legitimate layers:

1. **Verified Skills & Playbooks:** useful workflows become deterministic scripts/playbooks that the local model executes reliably on future runs.
2. **Private Local Memory:** preferences, directories, and context remain exclusively on the user's disk (encryptable with LUKS/TPM2).
3. **Open-Source Knowledge Network:** opt-in sharing of public skills and LoRA adapters trained strictly on open-weights models and open datasets.

### 4.3 Live Distro Model Catalog & P2P Knowledge Storage
To operate as a global open-source project without prohibitive central costs and without compromising user privacy, storage is separated into **3 physically independent layers**:

| Layer | Contents | Where It Lives | Privacy Rule |
| :--- | :--- | :--- | :--- |
| **1. Local Private Vault** | Emails, credentials (`chmod 600`), personal files, conversations, preferences, and audit logs | Exclusively on the user's disk (`~/.config/saviaos/` and `~/.local/share/saviaos/`) | **Never leaves the machine** (0% synced over P2P). |
| **2. Open-Source Model Weights** (`qwen3:8b`, `gemma3:4b`, `llama3.2:3b`, etc.) | GGUF/Ollama binaries updated as the community releases stronger models | Downloaded on demand from open registries (Ollama / Hugging Face) or shared over LAN/WireGuard via **SaviaOS Mesh**. The distro publishes only a lightweight signed catalog manifest (`models-catalog.json`, a few KB). | Free selection in Settings with RAM/disk detection and 1-click upgrades. |
| **3. Collective P2P Knowledge** (Skills, Agent Playbooks, Workflows, LoRAs) | Public automation packages (e.g., invoice triage, app recipes, open-weights LoRA adapters) | **Content-Addressed Storage (`sha256` / CID):** distributed local cache in `~/.local/share/saviaos/p2p-knowledge/` (configurable disk cap, e.g., 512 MB) synced across opt-in nodes via **SaviaOS Mesh / IPFS / BitTorrent** + community Git mirrors for bootstrap. | **Opt-in**, immutable by `sha256` hash, signed with **Ed25519**, and validated by `saviaos check-skill` before execution. |

---

## 5. Text & Voice Navigation (100% Offline)

Designed to run even on laptops without a dedicated GPU:

1. Capture via **PipeWire** with a global hotkey (*push-to-talk*) or **Silero VAD** (zero continuous recording outside activation).
2. Local transcription via **`whisper.cpp`** (or `sherpa-onnx`).
3. Dispatch to the **Router** (`saviaos`), showing the plan and requesting confirmation before any mutable/destructive action.
4. Optional short spoken reply via **`Piper`** or **`Kokoro`** + visual feedback in the shell.

---

## 6. Security: Kernel Boundary + 4 Open-Network Safeguards

### 6.1 Local Security (The Model Is Never the Boundary)
- Every execution goes through deterministic classification (`Safe` / `NeedsApproval` / `Blocked`).
- On Linux, processes run under native isolation (`systemd` hardening, `bwrap`/`unshare`, evolving toward `Landlock` + `seccomp` + `Polkit`). Even under *prompt injection*, the kernel denies access outside the sandbox.

### 6.2 Initial 4 Safeguards Against Poisoning in the Open-Source Network
1. **No direct writes to base weights:** initially, the open network only distributes versioned and signed **Skills/Playbooks and LoRA adapters** (Ed25519).
2. **Automated sandbox gate (Intelligence CI):** every contribution runs isolated against **regression benchmarks + prompt-injection/exfiltration *canary* tests** before publication.
3. **Attack-resilient aggregation (P2P/DiLoCo phase):** when distributed collaborative training begins, apply outlier-resistant aggregation (*trimmed mean* / *Krum*) and holdout validation before promoting checkpoints.
4. **Opt-in & strict data isolation:** private machine data never enters the public network; the Linux kernel always enforces local permission checks for any side effect.

---

## 7. Lean Roadmap

- **v0.1 (current):** RFC + `mkosi`/`systemd` configs + Rust `saviaos` binary with `doctor`, hybrid router (Local + 3 native slots), voice hook, and tested sandbox/guardrails.
- **v0.2:** Lightweight graphical shell (Wayland + text/voice command bar) + `saviaosd` Unix-socket daemon + native OS MCP server exposing tools to the 3 slots.
- **v0.3:** Bootable ISO with simple graphical installer (`Personal` vs `Enterprise`) + on-demand Flatpak apps (Krita/GIMP/Photopea, dev tools).
- **v0.4:** Local P2P Mesh (LAN/WireGuard pooling RAM/GPU with `llama.cpp RPC`) + signed Skills/LoRAs registry with anti-poisoning validation pipeline.
