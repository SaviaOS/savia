<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/SaviaOS/.github/main/assets/savia-banner-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/SaviaOS/.github/main/assets/savia-banner-light.svg" />
    <img alt="Savia" src="https://raw.githubusercontent.com/SaviaOS/.github/main/assets/savia-banner-light.svg" width="100%" />
  </picture>
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>Português (Brasil)</strong> · <a href="README.es.md">Español</a>
</p>

<p align="center">
  <strong>Savia</strong> — distribuição Linux limpa, acolhedora e AI-first construída sobre <strong>Debian 13 (Trixie)</strong>.
</p>

<p align="center">
  <a href="https://github.com/SaviaOS/savia/releases/latest"><img alt="Última Release" src="https://img.shields.io/github/v/release/SaviaOS/savia?color=E55935&label=SaviaOS&style=flat-square" /></a>
  <a href="https://github.com/SaviaOS/savia/actions/workflows/release.yml"><img alt="Pipeline de Release" src="https://img.shields.io/github/actions/workflow/status/SaviaOS/savia/release.yml?label=Release%20CI&style=flat-square" /></a>
</p>

---

## Download da Imagem (Releases Oficiais)

Baixe sempre a versão mais recente diretamente em [**GitHub Releases (`latest`)**](https://github.com/SaviaOS/savia/releases/latest):

| Arquitetura | Onde usar | Arquivos na Release |
| :--- | :--- | :--- |
| **Intel / AMD (`x86_64`)** | PCs e notebooks Intel / AMD (UEFI e BIOS Legacy), VirtualBox, VMware, Proxmox | `saviaos-vX.Y.Z-intel-x86_64.iso` + `saviaos-update-vX.Y.Z-amd64.tar.gz` |
| **ARM64 (`aarch64`)** | Mac Apple Silicon (UTM / QEMU), VMs e máquinas ARM64 (UEFI) | `saviaos-vX.Y.Z-arm64.iso` + `saviaos-update-vX.Y.Z-arm64.tar.gz` |

> Release dedicada **Intel / x86_64** também disponível em [`v0.1.0-intel`](https://github.com/SaviaOS/savia/releases/tag/v0.1.0-intel).

Verifique a integridade com o `SHA256SUMS.txt` disponível na release:

```bash
sha256sum -c --ignore-missing SHA256SUMS.txt
```

---

## Versionamento & Atualizações Automáticas (OTA)

A **SaviaOS** usa **SemVer** (`VERSION` + `Cargo.toml` + tags `vX.Y.Z` no GitHub) com pipeline automático em [`.github/workflows/release.yml`](.github/workflows/release.yml), notas categorizadas em [`.github/release.yml`](.github/release.yml) e atualizador nativo [`savia-update`](os/installer/savia-update):

- **Publicar uma nova versão com 1 comando (dispara CI + OTA + ISOs automaticamente):**
  ```bash
  bash scripts/release.sh 0.1.2
  ```
  O GitHub Actions roda os testes, gera os pacotes leves **OTA (`~3 MB`, `amd64` e `arm64`)**, gera as **ISOs completas (`intel-x86_64` e `arm64`)**, calcula `SHA256SUMS.txt` e publica a Release automaticamente com changelog.
- **No sistema operacional instalado (atualização automática):**
  - O timer `saviaos-updater.timer` (`systemd`) verifica novas releases a cada 6 horas, valida obrigatoriamente o **SHA-256**, faz backup em `/var/lib/saviaos/backups/` e aplica a atualização em segundo plano (com reload suave sem derrubar sua sessão).
  - Pode ser controlado em **Ajustes → Sistema** ou via terminal:
    ```bash
    savia-update status        # mostra versão atual e último check
    savia-update check         # consulta última Release no GitHub
    sudo savia-update apply    # baixa, valida SHA-256 e atualiza agora
    sudo savia-update rollback # volta instantaneamente para a versão anterior
    ```

---

## Como instalar

### Em um PC ou Notebook real (`saviaos-vX.Y.Z-intel-x86_64.iso`)
1. Grave a ISO em um pendrive (4 GB+) usando **BalenaEtcher**, **Rufus** (modo DD/ISO), **Ventoy** ou `dd`:
   ```bash
   sudo dd if=saviaos-vX.Y.Z-intel-x86_64.iso of=/dev/sdX bs=4M status=progress oflag=sync
   ```
2. Dê boot pelo pendrive (UEFI ou Legacy BIOS; se necessário, desative *Secure Boot* no BIOS).
3. No menu GRUB, selecione **`Instalar SaviaOS X.Y.Z (PC / Notebook - Escolher Disco e Wi-Fi)`**:
   - Permite escolher rede **Wi-Fi/Ethernet**, criar seu **usuário/senha** e escolher o **disco/partição** com segurança (não apaga discos sem confirmação).
   - Se a tela piscar/ficar preta em alguma GPU antiga ou NVIDIA, use **`Modo Seguro Video nomodeset`**.
4. Ao concluir e reiniciar, a máquina entra direto no desktop Wayland da **Savia**.

> **Requisito durante a instalação:** conexão com a internet (Wi-Fi ou cabo), pois o instalador baixa os pacotes atualizados do Debian 13 + firmware `non-free-firmware` (microcode Intel/AMD, `iwlwifi`, áudio SOF, Vulkan/VA-API) + ambiente Wayland.

### Em VM (UTM no Mac Apple Silicon, VirtualBox, QEMU)
- Selecione `saviaos-vX.Y.Z-arm64.iso` (Mac Apple Silicon) ou `saviaos-vX.Y.Z-intel-x86_64.iso` (x86_64).
- No GRUB, você pode usar **`Instalar SaviaOS X.Y.Z (Automatico - VM / Disco Dedicado)`** para instalação 100% desassistida (conta padrão: `savia` / senha `savia`, troca livre após o boot).

---

## O que vem na Savia 0.1

- **Base limpa Debian 13 Minimal:** zero Snap, áudio **PipeWire**, isolamento com **Bubblewrap** e **Podman**, suporte a **Flatpak (Flathub)** e **NetworkManager** + firmware de hardware real.
- **Desktop Wayland (`labwc`) com identidade Terracota:** barra superior nativa, Dock, Launchpad em grid, alternância de tema **Escuro / Claro** ao vivo e papéis de parede exclusivos (*Terracota Dusk* e *Alabaster Dawn*).
- **Chat da Savia & Cérebro Híbrido:** formatação Markdown editorial com syntax highlighting, **Ollama** local + **Mesh** para nós remotos (com token de cluster e seleção por RTT) + integração para CLIs externos (`@antigravity`, `@codex`, `@claude`).
- **Documentos & Produtividade:** **Savia Docs** (leitor/editor local de Markdown, planilhas `.csv` editáveis, código e preview/exportação `.docx` via `pandoc`), **Evince** (PDF) e Web Apps dedicados do **Google Documentos** e **Google Planilhas**.

---

## Compilar suas próprias ISOs a partir do código

Requer Docker (funciona no macOS Apple Silicon e em Linux):

```bash
# Gera saviaos-vX.Y.Z-intel-x86_64.iso e saviaos-vX.Y.Z-arm64.iso + SHA256SUMS.txt
bash os/installer/build-iso.sh all

# Ou individualmente:
bash os/installer/build-iso.sh amd64
bash os/installer/build-iso.sh arm64
```

Para subir apenas um **nó Mesh em Docker** em uma VPS:

```bash
cd os/docker
cp .env.example .env 2>/dev/null || echo "SAVIAOS_CLUSTER_TOKEN=$(openssl rand -hex 24)" > .env
docker compose up -d --build
```

---

## Documentação

| Documento | Português (Brasil) | English | Español |
| :--- | :--- | :--- | :--- |
| **Arquitetura técnica (RFC-001)** | [`docs/pt-BR/RFC-001-architecture.md`](docs/pt-BR/RFC-001-architecture.md) | [`docs/RFC-001-architecture.md`](docs/RFC-001-architecture.md) | [`docs/es/RFC-001-architecture.md`](docs/es/RFC-001-architecture.md) |
| **Visão geral dos componentes** | [`docs/pt-BR/OVERVIEW.md`](docs/pt-BR/OVERVIEW.md) | [`docs/OVERVIEW.md`](docs/OVERVIEW.md) | [`docs/es/OVERVIEW.md`](docs/es/OVERVIEW.md) |
| **Identidade visual Terracota** | [`BRAND.pt-BR.md`](https://github.com/SaviaOS/.github/blob/main/BRAND.pt-BR.md) | [`SaviaOS/.github/BRAND.md`](https://github.com/SaviaOS/.github/blob/main/BRAND.md) | [`BRAND.es.md`](https://github.com/SaviaOS/.github/blob/main/BRAND.es.md) |
