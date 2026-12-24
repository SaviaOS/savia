<p align="center">
  <a href="../RFC-001-architecture.md">English</a> · <strong>Português (Brasil)</strong> · <a href="../es/RFC-001-architecture.md">Español</a> · <a href="../../README.pt-BR.md">README</a>
</p>

# RFC-001: Arquitetura do SaviaOS (v0.1)

- **Status:** Draft / v0.1
- **Foco inicial:** Uso pessoal (desktop leve + desenvolvimento + uso diário), com perfil `enterprise` ativável na instalação/imagem.
- **Base Linux:** Debian Minimal (via `mkosi`, zero Snap, zero legado Ubuntu).
- **Núcleo:** Rust (`std`-first, daemon/shell leve + isolamento nativo Linux).

---

## 1. Problema e Tese

Sistemas desktop tradicionais foram desenhados em torno de dezenas de apps isolados e menus manuais. Por outro lado, tentar usar uma IA proprietária via scraping de GUI web quebra com anti-bot, viola Termos de Uso e expõe dados privados.

O **SaviaOS** resolve isso com uma arquitetura aberta em duas frentes:

1. **Base Linux mínima e limpa:** Debian Minimal reproduzível via `mkosi`, áudio moderno (`PipeWire`), Wayland leve, apps isolados via `Flatpak` e ambientes dev via `Podman`/`Distrobox`.
2. **Cérebro Híbrido (1 Motor Local Free + 3 Aberturas Nativas):**
   - **Motor Local Free (padrão):** roda localmente (`ollama` / `llama.cpp`), custo zero, offline, privado — cuida do dia a dia do OS e evolui por memória local + skills/playbooks verificados + rede open-source.
   - **3 Aberturas Nativas (BYO Official CLI):** slots de primeira classe para **Antigravity (`agy`)**, **Codex (`codex`)** e **Claude Code (`claude`)**. O usuário autentica diretamente os CLIs oficiais que já utiliza; o OS apenas expõe MCPs e sandbox com segurança uniforme.

---

## 2. Arquitetura em Camadas

```text
┌────────────────────────────────────────────────────────────────────┐
│ 4. Shell Amigável (Wayland leve + Texto & Voz Offline)             │
│    PipeWire → Silero VAD → whisper.cpp → Router → Piper/Kokoro     │
│    Apps sob demanda via Flatpak (Krita/GIMP/Photopea, Zed, Browser)│
├────────────────────────────────────────────────────────────────────┤
│ 3. SaviaOS Core (Rust — saviaos / saviaosd)                        │
│    • Router Híbrido: Local Free | @antigravity | @codex | @claude  │
│    • Skill/Playbook Store (versionado e assinado)                  │
│    • Policy Gate (Safe / NeedsApproval / Blocked)                  │
├────────────────────────────────────────────────────────────────────┤
│ 2. Isolamento Nativo Linux (Fronteira Real de Segurança)           │
│    UID/GID por role, systemd hardening, namespaces, Landlock,      │
│    seccomp, Polkit (confirmação humana em ações críticas)          │
├────────────────────────────────────────────────────────────────────┤
│ 1. Base Debian Minimal (mkosi)                                     │
│    Kernel Linux LTS, systemd, PipeWire, Wayland, Flatpak, Podman   │
│    Perfis declarativos: personal (padrão) | enterprise             │
└────────────────────────────────────────────────────────────────────┘
```

---

## 3. Perfis de Instalação (`personal` vs `enterprise`)

O mesmo repositório gera as duas variantes por perfil `mkosi`:

| Aspecto | `personal` (foco v0.1) | `enterprise` |
| :--- | :--- | :--- |
| **Objetivo** | Leveza, dev, criação e uso diário | Segurança, auditoria e gestão de frota |
| **Roles Linux** | Usuário principal + sandbox para execução da IA | Roles por cargo (`UID/GID`, `Landlock`, `Polkit`, SSO) |
| **Rede de IA** | Local + **opt-in** na rede open-source de skills/LoRAs | **Mesh privado** apenas na LAN/VPN da empresa (zero saída externa) |
| **Aprovações** | Confirmação local rápida para comandos de risco | Políticas centrais + log imutável (`auditd`/journald) |

---

## 4. Cérebro Híbrido: Motor Local Free + 3 Aberturas Nativas

### 4.1 Regras de Roteamento
1. **Override explícito:** prefixo `@antigravity` (`@agy`), `@codex`, `@claude` ou `@local` envia diretamente ao motor pedido.
2. **Padrão (Local-First):** comandos cotidianos do OS, arquivos, voz, resumos e rotinas rápidas vão para o **Motor Local Free** (custo zero, latência baixa, dados não saem da máquina).
3. **Escalonamento para Frontier (opcional):** tarefas complexas (ex: arquitetura, refatoração grande, auditoria profunda) podem escalar automaticamente para o slot configurado pelo usuário — respeitando os termos de cada CLI oficial autenticado na própria máquina.

### 4.2 Como o Motor Local "Aprende" com Segurança e Legalidade
Provedores frontier proíbem usar suas respostas para destilar/treinar pesos de modelos concorrentes. Por isso, o aprendizado do SaviaOS funciona em três camadas legítimas:

1. **Skills e Playbooks verificados:** fluxos úteis viram scripts/workflows determinísticos que o modelo local executa com precisão em chamadas futuras.
2. **Memória local privada:** preferências, diretórios e contexto ficam exclusivamente no disco do usuário (criptografável com LUKS/TPM2).
3. **Rede Open-Source de Conhecimento:** troca opcional de skills públicas e adaptadores LoRA treinados sobre modelos e dados open-weights/abertos.

### 4.3 Catálogo Vivo de Modelos da Distro e Onde Ficam os Dados do Conhecimento P2P
Para funcionar como projeto open-source global sem custo central proibitivo e sem expor privacidade do usuário, o armazenamento é dividido em **3 camadas físicas independentes**:

| Camada | Conteúdo | Onde fica guardado | Regra de Privacidade |
| :--- | :--- | :--- | :--- |
| **1. Cofre Privado Local** | E-mails, senhas (`chmod 600`), arquivos pessoais, conversas, preferências e auditoria | Exclusivamente no disco do usuário (`~/.config/saviaos/` e `~/.local/share/saviaos/`) | **Nunca sai da máquina** (0% sincronizado no P2P). |
| **2. Pesos de Modelos Open-Source** (`qwen3:8b`, `gemma3:4b`, `llama3.2:3b`, etc.) | Binários GGUF/Ollama atualizados conforme a comunidade lança modelos melhores | Baixados sob demanda de registries abertos (Ollama / Hugging Face) ou compartilhados na LAN/WireGuard via **SaviaOS Mesh**. A distro publica apenas um **manifesto leve de catálogo** (`models-catalog.json`, poucos KB, assinado). | Escolha livre nos Ajustes com detecção de RAM/disco e upgrade em 1 clique. |
| **3. Conhecimento Coletivo P2P** (Skills, Playbooks de Agentes, Workflows, LoRAs) | Pacotes públicos de automação (ex: triagem de boletos, receitas de apps, adaptadores LoRA open-weights) | **Content-Addressed Storage (`sha256` / CID)**: cache local distribuído em `~/.local/share/saviaos/p2p-knowledge/` (limite configurável em disco, ex: 512 MB) sincronizado entre nós opt-in via **SaviaOS Mesh / IPFS / BitTorrent** + mirrors Git comunitários para bootstrap. | **Opt-in**, imutável por hash `sha256`, assinado com **Ed25519** e validado pelo `saviaos check-skill` antes de executar. |

---

## 5. Navegação por Texto e Voz (100% Offline)

Fluxo pensado para rodar até em notebooks sem GPU dedicada:

1. Captura via **PipeWire** com atalho global (*push-to-talk*) ou **Silero VAD** (zero gravação contínua fora de ativação).
2. Transcrição local via **`whisper.cpp`** (ou `sherpa-onnx`).
3. Despacho para o **Router** (`saviaos`), exibindo plano e pedindo confirmação antes de qualquer ação mutável/destrutiva.
4. Resposta curta falada opcional via **`Piper`** ou **`Kokoro`** + feedback visual na shell.

---

## 6. Segurança: Fronteira no Kernel + 4 Travas da Rede Aberta

### 6.1 Segurança Local (o modelo nunca é a fronteira)
- Toda execução passa por classificação determinística (`Safe` / `NeedsApproval` / `Blocked`).
- No Linux, processos executam sob isolamento nativo (`systemd` hardening, `bwrap`/`unshare`, evoluindo para `Landlock` + `seccomp` + `Polkit`). Mesmo em caso de *prompt injection*, o kernel nega acesso fora da sandbox.

### 6.2 As 4 Travas Iniciais contra Envenenamento na Rede Open-Source
1. **Sem escrita direta nos pesos base:** na fase inicial, a rede aberta só distribui **Skills/Playbooks e adaptadores LoRA versionados e assinados** (Ed25519).
2. **Gate automático em sandbox (CI da inteligência):** qualquer contribuição roda isolada contra **benchmarks de regressão + testes *canary* de prompt-injection/exfiltração** antes de ser publicada.
3. **Agregação resistente a ataque (fase P2P/DiLoCo):** quando houver treino colaborativo distribuído, usar filtros robustos contra outliers (*trimmed mean* / *Krum*) e validação em conjunto *holdout* antes de promover checkpoints.
4. **Opt-in e isolamento de dados:** dados privados da máquina nunca entram na rede pública; o kernel Linux continua exigindo permissão local para qualquer efeito colateral.

---

## 7. Roadmap Enxuto

- **v0.1 (atual):** RFC + configs `mkosi`/`systemd` + binário Rust `saviaos` com `doctor`, roteador híbrido (Local + 3 slots nativos), hook de voz e sandbox/guardrails testados.
- **v0.2:** Shell gráfica leve (Wayland + barra de comando texto/voz) + daemon `saviaosd` em socket Unix + MCP server nativo do OS para expor ferramentas aos 3 slots.
- **v0.3:** Imagem ISO bootável com instalador gráfico simples (`Pessoal` vs `Enterprise`) + instalação sob demanda de apps Flatpak (Krita/GIMP/Photopea, dev tools).
- **v0.4:** Mesh P2P local (LAN/WireGuard para somar RAM/GPU com `llama.cpp RPC`) + registro assinado de Skills/LoRAs com pipeline de validação anti-envenenamento.
