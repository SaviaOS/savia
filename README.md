<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/SaviaOS/.github/main/assets/savia-banner-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/SaviaOS/.github/main/assets/savia-banner-light.svg" />
    <img alt="Savia" src="https://raw.githubusercontent.com/SaviaOS/.github/main/assets/savia-banner-light.svg" width="100%" />
  </picture>
</p>

<p align="center">
  <strong>Savia 0.1</strong> — distribuição Linux limpa, acolhedora e AI-first construída sobre <strong>Debian 13 (Trixie)</strong>.
</p>

---

## Download da Imagem (ISO v0.1.0)

Baixe a ISO correspondente à sua máquina diretamente em [**GitHub Releases (`v0.1.0`)**](https://github.com/SaviaOS/savia/releases/tag/v0.1.0):

| Arquitetura | Onde usar | Arquivo |
| :--- | :--- | :--- |
| **`amd64` (`x86_64`)** | PCs e notebooks Intel / AMD (UEFI e BIOS Legacy), VirtualBox, VMware, Proxmox | `savia-0.1-amd64.iso` |
| **`arm64` (`aarch64`)** | Mac Apple Silicon (UTM / QEMU), VMs e máquinas ARM64 (UEFI) | `savia-0.1-arm64.iso` |

Verifique a integridade com `SHA256SUMS.txt` disponível na mesma release:

```bash
sha256sum -c SHA256SUMS.txt
```

---

## Como instalar

### Em um PC ou Notebook real (`savia-0.1-amd64.iso`)
1. Grave `savia-0.1-amd64.iso` em um pendrive (4 GB+) usando **BalenaEtcher**, **Rufus** (modo DD/ISO), **Ventoy** ou `dd`:
   ```bash
   sudo dd if=savia-0.1-amd64.iso of=/dev/sdX bs=4M status=progress oflag=sync
   ```
2. Dê boot pelo pendrive (UEFI ou Legacy BIOS; se necessário, desative *Secure Boot* no BIOS).
3. No menu GRUB, selecione **`Instalar Savia 0.1 (PC / Notebook - Escolher Disco e Wi-Fi)`**:
   - Permite escolher rede **Wi-Fi/Ethernet**, criar seu **usuário/senha** e escolher o **disco/partição** com segurança (não apaga discos sem confirmação).
   - Se a tela piscar/ficar preta em alguma GPU antiga ou NVIDIA, use **`Modo Seguro Video nomodeset`**.
4. Ao concluir e reiniciar, a máquina entra direto no desktop Wayland da **Savia**.

> **Requisito durante a instalação:** conexão com a internet (Wi-Fi ou cabo), pois o instalador baixa os pacotes atualizados do Debian 13 + firmware `non-free-firmware` + ambiente Wayland.

### Em VM (UTM no Mac Apple Silicon, VirtualBox, QEMU)
- Selecione `savia-0.1-arm64.iso` (Mac Apple Silicon) ou `savia-0.1-amd64.iso` (x86_64).
- No GRUB, você pode usar **`Instalar Savia 0.1 (Automatico - VM / Disco Dedicado)`** para instalação 100% desassistida (conta padrão: `savia` / senha `savia`, troca livre após o boot).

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
# Gera savia-0.1-amd64.iso e savia-0.1-arm64.iso + SHA256SUMS.txt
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

- [Arquitetura técnica (`docs/RFC-001-architecture.md`)](docs/RFC-001-architecture.md)
- [Visão geral dos componentes (`docs/OVERVIEW.md`)](docs/OVERVIEW.md)
- [Identidade visual Terracota (`SaviaOS/.github`)](https://github.com/SaviaOS/.github/blob/main/BRAND.md)
