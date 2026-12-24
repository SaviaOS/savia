#!/usr/bin/env bash
# Bootstrap do SaviaOS em uma VM Debian 13 (Trixie) ARM64 (ex: UTM no Apple Silicon)
# Uso dentro da VM (a partir da raiz do repo ou pasta compartilhada):
#   bash os/bootstrap.sh [--mode=personal|enterprise] [--no-ollama] [--pull-model=qwen2.5:3b]
set -euo pipefail

MODE="personal"
INSTALL_OLLAMA=1
PULL_MODEL=""

for arg in "$@"; do
  case "$arg" in
    --mode=personal) MODE="personal" ;;
    --mode=enterprise) MODE="enterprise" ;;
    --no-ollama) INSTALL_OLLAMA=0 ;;
    --pull-model=*) PULL_MODEL="${arg#*=}" ;;
    -h|--help)
      echo "Uso: bash os/bootstrap.sh [--mode=personal|enterprise] [--no-ollama] [--pull-model=qwen2.5:3b]"
      exit 0
      ;;
    *)
      echo "Argumento desconhecido: $arg" >&2
      exit 2
      ;;
  esac
done

SUDO=""
if [[ "${EUID}" -ne 0 ]]; then
  SUDO="sudo"
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "==> [1/5] Atualizando pacotes base Debian (zero Snap)..."
$SUDO apt-get update
$SUDO apt-get install -y --no-install-recommends \
  openssh-server curl git ca-certificates \
  pipewire pipewire-audio wireplumber \
  bubblewrap podman python3 ripgrep \
  build-essential pkg-config rustc cargo

if [[ "$MODE" == "personal" ]]; then
  echo "==> [2/5] Instalando perfil PESSOAL (Wayland leve + dev + docs)..."
  $SUDO apt-get install -y --no-install-recommends \
    sway waybar foot wl-clipboard xdg-desktop-portal-wlr \
    flatpak distrobox firefox-esr pandoc fonts-dejavu-core
  $SUDO flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo || true
else
  echo "==> [2/5] Instalando perfil ENTERPRISE (auditoria + rede privada)..."
  $SUDO apt-get install -y --no-install-recommends \
    auditd apparmor wireguard-tools nftables tpm2-tools
fi

echo "==> [3/5] Habilitando SSH..."
$SUDO systemctl enable --now ssh

if [[ "$INSTALL_OLLAMA" == "1" ]] && ! command -v ollama >/dev/null 2>&1; then
  echo "==> [4/5] Instalando Motor Local Free (Ollama)..."
  TMP_INSTALLER="$(mktemp)"
  curl -fsSL https://ollama.com/install.sh -o "$TMP_INSTALLER"
  $SUDO sh "$TMP_INSTALLER"
  rm -f "$TMP_INSTALLER"
else
  echo "==> [4/5] Ollama já presente ou pulado (--no-ollama)."
fi

if [[ -n "$PULL_MODEL" ]] && command -v ollama >/dev/null 2>&1; then
  echo "==> Baixando modelo leve para CPU: $PULL_MODEL"
  ollama pull "$PULL_MODEL"
fi

echo "==> [5/5] Compilando e instalando SaviaOS..."
if [[ -f "${REPO_DIR}/Cargo.toml" ]]; then
  (cd "$REPO_DIR" && cargo build --release)
  $SUDO install -m 0755 "${REPO_DIR}/target/release/saviaos" /usr/local/bin/saviaos
else
  echo "Aviso: Cargo.toml não encontrado em ${REPO_DIR}; pulei o build do saviaos." >&2
fi

# Atalho amigável no Sway: Super+Space abre direto a barra de demandas do SaviaOS
if [[ "$MODE" == "personal" ]]; then
  mkdir -p "${HOME}/.config/sway"
  if [[ ! -f "${HOME}/.config/sway/config" ]]; then
    cat > "${HOME}/.config/sway/config" <<'EOF'
set $mod Mod4
set $term foot

output * bg #12141a solid_color
default_border pixel 2

# Barra de demandas SaviaOS (Super + Space) e terminal (Super + Enter)
bindsym $mod+space exec $term -T "SaviaOS" -e saviaos
bindsym $mod+Return exec $term
bindsym $mod+Shift+q kill
bindsym $mod+Shift+e exit

bar {
    position top
    status_command while date +'%d/%m %H:%M'; do sleep 30; done
    colors {
        background #12141a
        statusline #e6edf3
    }
}
EOF
  fi
fi

echo
echo "=== SaviaOS Bootstrap concluído (modo: ${MODE}) ==="
if command -v saviaos >/dev/null 2>&1; then
  saviaos doctor
fi
echo
echo "IPs da VM para conectar via SSH do Mac:"
hostname -I || true
echo "Exemplo: ssh ${USER}@$(hostname -I | awk '{print $1}')"
echo "Para abrir o ambiente gráfico leve: sway"
