# AIOS — Visão Geral do Projeto

**AIOS** é um sistema operacional open-source **AI-first** construído sobre **Debian 13 Minimal** (zero Snap, zero bloat), com desktop Wayland nativo, assistente executivo capaz de disparar tarefas reais no sistema, central de agentes autônomos e catálogo vivo de modelos open-source — mantendo a fronteira real de segurança e privilégios no kernel Linux.

---

## 1. Proposta de Valor

1. **Assistente Executivo Nativo do OS:** conversa naturalmente (texto ou voz), pesquisa dados ao vivo e **executa ações reais** na máquina — abrir sites/apps/pastas, criar e resumir documentos, controlar volume por programa, ajustar a Dock, capturar tela e criar agentes recorrentes.
2. **Agentes & Automações do Dia a Dia com Aprovação Humana:** rotinas em segundo plano (começando pelo **Agente de E-mail por Temas** via IMAP/SMTP, **Resumo Diário** e **Organizador de Documentos**) que classificam, resumem e enviam rascunhos editáveis para uma **Fila de Aprovações** antes de qualquer ação externa sensível.
3. **Cérebro Híbrido & Open-Source Global:** roda localmente de graça via **Ollama** + **AIOS Mesh (P2P LAN/WireGuard)** com catálogo selecionável de modelos (**Qwen 3, Gemma 3, Llama 3.2, DeepSeek R1**), além de aceitar chaves de API na nuvem (**Gemini, OpenAI, Claude, OpenRouter**) e os **3 slots nativos CLI** (`@antigravity`, `@codex`, `@claude`).
4. **Segurança no OS, nunca só no prompt:** sistema de **Privilégios e Execução de Ferramentas** nos Ajustes (`Desativado` | `Aprovar` | `Automático`), registro de auditoria, bloqueio determinístico de comandos destrutivos em Rust e isolamento em sandbox Linux (`bubblewrap` + hardening `systemd`).

---

## 2. Arquitetura em Camadas

```mermaid
flowchart TD
    subgraph UI["Camada 4 — Desktop Wayland & Apps Nativos"]
        Topbar["aios-topbar (Menu Bar + Tray SNI + Mixer Rapido)"]
        Dock["aios-dock (Glass Dock + Stack + Lixeira XDG)"]
        Launchpad["aios-launchpad (Grid de Apps)"]
        HUD["aios-hud (GTK4 + WebKitGTK)"]
        Chat["aios-shell.html (Chat + Agentes + Aprovacoes)"]
        Files["aios-files.html (AIOS Arquivos estilo Finder)"]
        Settings["aios-settings.html (Ajustes estilo macOS)"]
        Theme["aios-theme (Dark / Light ao vivo via SIGUSR2)"]
        HUD --> Chat
        HUD --> Files
        HUD --> Settings
    end

    subgraph Bridge["Camada 3 — AIOS Local Bridge (porta 7777)"]
        Server["aios-ui-server.py (ThreadingHTTPServer)"]
        Exec["Motor Executivo de Tarefas + Protocolo ACAO"]
        Agents["Agendador de Agentes + Email IMAP/SMTP + Fila de Aprovacoes"]
        Policy["Gate de Privilegios (permissions.json + audit.json)"]
        Audio["Mixer PipeWire por Programa (pw-dump + wpctl)"]
        Models["Catalogo Vivo de Modelos + Pull Ollama + AIOS Mesh UDP 7789"]
        Server --> Policy
        Policy --> Exec
        Policy --> Agents
        Server --> Audio
        Server --> Models
    end

    subgraph Core["Camada 2 — AIOS Core (Rust) & Isolamento Linux"]
        RustCore["aios CLI / Router / Sandbox (main.rs, router.rs, sandbox.rs)"]
        Kernel["Linux Sandbox: bubblewrap (bwrap) + systemd hardening + Polkit"]
        RustCore --> Kernel
    end

    subgraph Base["Camada 1 — Base Debian 13 Minimal (ARM64 / AMD64)"]
        OS["Debian Trixie + labwc (Wayland) + PipeWire + Podman + WireGuard + Chromium + ArtCraft"]
    end

    UI <--> Bridge
    Bridge --> Core
    Bridge --> OS
    Core --> OS
```

---

## 3. Componentes do Repositório

| Camada | Arquivos | Papel |
| :--- | :--- | :--- |
| **Core Rust** | `src/main.rs`, `src/router.rs`, `src/sandbox.rs` | CLI `aios` (`doctor`, `ask`, `voice`, `check-skill`), roteador híbrido, trava anti-comandos destrutivos, wrapper `bwrap` e validador de manifesto de skills. |
| **Backend Local** | `os/installer/aios-ui-server.py` | Servidor HTTP local (`127.0.0.1:7777`): chat conversacional multi-provedor, motor executivo de ações do OS, agendador de agentes, IMAP/SMTP, fila de aprovações, privilégios/auditoria, AIOS Mesh P2P, catálogo de modelos Ollama, APIs do AIOS Arquivos e mixer PipeWire por programa. |
| **Container Nativo** | `os/installer/aios-hud` | Janela GTK4 + WebKitGTK com 3 modos (`Chat`, `--settings=<aba>`, `--files=<local>`), voz (`--voice`), execuções (`--run`) e tema escuro/claro ao vivo (`SIGUSR2`). |
| **Interfaces** | `os/installer/aios-shell.html`, `aios-files.html`, `aios-settings.html` | Chat + Execuções, AIOS Arquivos estilo macOS Finder (barra de diretórios oculta por padrão + Quick Look + Lixeira XDG) e Ajustes do Sistema com Privilégios, Catálogo de Modelos, Conhecimento P2P e Som por programa. |
| **Desktop Wayland** | `os/installer/aios-topbar`, `aios-dock`, `aios-launchpad`, `aios-theme` | Menu Bar superior com tray SNI + mixer rápido de som, Dock glass com Stack e Lixeira, Launchpad em grid e alternador global de tema Dark/Light. |
| **Catálogos** | `os/installer/models-catalog.json`, `catalog/models.json` | Manifestos leves da distro para seleção e download em 1 clique de modelos open-source (`qwen3:8b`, `gemma3:4b`, `qwen3:4b`, `llama3.2:3b`, `qwen3:1.7b`, `qwen2.5:1.5b`, `gemma3:12b`, `deepseek-r1:8b`). |
| **Build & Imagem** | `os/utm/build-utm.sh`, `os/installer/build-iso.sh`, `os/mkosi.conf`, `os/systemd/aiosd.service` | Build da VM UTM (`AIOS.utm` Debian 13 ARM64), ISO bootável automatizada e perfis `mkosi` (`personal` e `enterprise`). |

---

## 4. Segurança, Privilégios e Armazenamento P2P

- **Privilégios por ferramenta (`~/.config/aios/permissions.json`):** cada capacidade (Busca Web, Leitura/Escrita de Arquivos, Apps Desktop, Leitura/Envio de E-mails, Terminal, Containers) pode ser configurada em `Desativado`, `Aprovar` ou `Automático`, com registro em `~/.config/aios/audit.json`.
- **3 Camadas de Dados (detalhadas na Seção 4.3 da `docs/RFC-001-architecture.md`):**
  1. **Cofre Privado Local (`~/.config/aios/`):** e-mails, senhas (`chmod 600`), conversas e arquivos pessoais — **0% compartilhado no P2P**.
  2. **Pesos Open-Source (`models-catalog.json`):** baixados via registries abertos (Ollama / Hugging Face) ou compartilhados via AIOS Mesh na LAN/WireGuard.
  3. **Conhecimento Coletivo P2P (`~/.local/share/aios/p2p-knowledge/`):** apenas skills, playbooks e LoRAs públicos endereçados por `sha256`, assinados com Ed25519 e validados em sandbox (`aios check-skill`).

---

## 5. Como Executar e Evoluir

```bash
# 1. Testes unitários do núcleo Rust
cargo test
cargo run -- doctor

# 2. Build da VM pré-instalada para UTM (ARM64)
bash os/utm/build-utm.sh

# 3. Build Debian Minimal via mkosi (host Linux)
mkosi -C os --profile=personal build
```

### Próximos Marcos
1. **Browser Agent (CDP/Playwright no Chromium):** automação assistida em abas logadas com permissão dedicada e confirmação humana antes de envios.
2. **Pareamento 1-clique com GPU do Host / AIOS Mesh:** rodar `qwen3:8b` / `gemma3:4b` com aceleração Metal/GPU.
3. **Daemon Rust `aiosd` + MCP Server nativo:** expor as ferramentas do OS com política uniforme para `@antigravity`, `@codex` e `@claude`.
4. **Distribuição P2P real de Skills assinadas (Ed25519)** + **Voz offline completa (`whisper.cpp` + `Piper`)**.
