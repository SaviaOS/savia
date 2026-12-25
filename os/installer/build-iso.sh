#!/usr/bin/env bash
# Constrói as ISOs bootáveis oficiais do SaviaOS a partir do Debian 13 (Trixie):
#   bash os/installer/build-iso.sh amd64   -> os/iso/saviaos-vX.Y.Z-intel-x86_64.iso (PC / Notebook Intel/AMD — UEFI + BIOS)
#   bash os/installer/build-iso.sh arm64   -> os/iso/saviaos-vX.Y.Z-arm64.iso (Mac Apple Silicon UTM / ARM64 — UEFI)
#   bash os/installer/build-iso.sh all     -> gera ambas + SHA256SUMS.txt
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ISO_DIR="${REPO_DIR}/os/iso"
DEBIAN_VER="13.8.0"
SAVIAOS_VERSION="${SAVIAOS_VERSION:-$(tr -d '[:space:]' < "${REPO_DIR}/VERSION" 2>/dev/null || echo '0.1.0')}"
SAVIAOS_VERSION="${SAVIAOS_VERSION#v}"
VER_SLUG="${SAVIAOS_VERSION//./_}"

sha256_check() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c -
  else
    shasum -a 256 -c -
  fi
}

sha256_list() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$@"
  else
    shasum -a 256 "$@"
  fi
}

ARCH_ARG="${1:-all}"
INSIDE_FLAG="${2:-}"

if [[ "$ARCH_ARG" == "all" && "$INSIDE_FLAG" != "--inside-linux" ]]; then
  SAVIAOS_VERSION="$SAVIAOS_VERSION" bash "$0" amd64
  SAVIAOS_VERSION="$SAVIAOS_VERSION" bash "$0" arm64
  (cd "$ISO_DIR" && sha256_list "saviaos-v${SAVIAOS_VERSION}-intel-x86_64.iso" "saviaos-v${SAVIAOS_VERSION}-arm64.iso" > SHA256SUMS.txt)
  echo "==> SHA256SUMS.txt gerado:"
  cat "${ISO_DIR}/SHA256SUMS.txt"
  exit 0
fi

case "$ARCH_ARG" in
  amd64|x86_64)
    TARGET_ARCH="amd64"
    OUT_SUFFIX="intel-x86_64"
    DOCKER_PLAT="linux/amd64"
    INSTALL_SUB="install.amd"
    BASE_SHA256="3770c7a54890f7574a68a8b402e553806a81d6bccfb379554caad3a9a857931e"
    VOLID="SAVIA_${VER_SLUG}_AMD64"
    ;;
  arm64|aarch64)
    TARGET_ARCH="arm64"
    OUT_SUFFIX="arm64"
    DOCKER_PLAT="linux/arm64"
    INSTALL_SUB="install.a64"
    BASE_SHA256="f4e05f67b5c74e3ff7b24c2a8f889960f9eb31fe0c1ac8513d27d5656958b6b3"
    VOLID="SAVIA_${VER_SLUG}_ARM64"
    ;;
  *)
    echo "Uso: $0 [amd64|arm64|all]" >&2
    exit 1
    ;;
esac

BASE_ISO="${ISO_DIR}/debian-${DEBIAN_VER}-${TARGET_ARCH}-netinst.iso"
BASE_URL="https://cdimage.debian.org/debian-cd/current/${TARGET_ARCH}/iso-cd/debian-${DEBIAN_VER}-${TARGET_ARCH}-netinst.iso"
ARCHIVE_URL="https://cdimage.debian.org/cdimage/archive/${DEBIAN_VER}/${TARGET_ARCH}/iso-cd/debian-${DEBIAN_VER}-${TARGET_ARCH}-netinst.iso"
OUT_ISO="${ISO_DIR}/saviaos-v${SAVIAOS_VERSION}-${OUT_SUFFIX}.iso"

mkdir -p "$ISO_DIR"

# Baixa e valida a ISO base oficial Debian 13 (no host antes de entrar no Docker)
if [[ "$INSIDE_FLAG" != "--inside-linux" ]]; then
  if [[ ! -f "$BASE_ISO" ]]; then
    echo "==> [${TARGET_ARCH}] Baixando ISO oficial Debian ${DEBIAN_VER} (${TARGET_ARCH})..."
    curl -fL --retry 3 -C - -o "$BASE_ISO" "$BASE_URL" || curl -fL --retry 3 -C - -o "$BASE_ISO" "$ARCHIVE_URL"
  fi
  echo "==> [${TARGET_ARCH}] Verificando SHA256 da ISO base..."
  echo "${BASE_SHA256}  ${BASE_ISO}" | sha256_check

  if [[ "$(uname -s)" == "Darwin" ]]; then
    echo "==> [${TARGET_ARCH}] Rodando remasterização dentro do Docker (${DOCKER_PLAT})..."
    exec docker run --rm --platform "$DOCKER_PLAT" \
      -e "SAVIAOS_VERSION=${SAVIAOS_VERSION}" \
      -v "${REPO_DIR}:/work" \
      debian:trixie-slim \
      bash /work/os/installer/build-iso.sh "$TARGET_ARCH" --inside-linux
  fi
fi

export DEBIAN_FRONTEND=noninteractive
echo "==> [${TARGET_ARCH}] [1/4] Verificando ferramentas de build (xorriso, cpio, rustc, cargo)..."
if ! command -v xorriso >/dev/null 2>&1 || ! command -v cpio >/dev/null 2>&1 || ! command -v cargo >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends xorriso cpio gzip rustc cargo >/dev/null
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "==> [${TARGET_ARCH}] [2/4] Compilando binário nativo Savia/SaviaOS (${TARGET_ARCH})..."
CARGO_TARGET_DIR="${WORK}/cargo-target" cargo build --release --manifest-path "${REPO_DIR}/Cargo.toml"
SAVIAOS_BIN="${WORK}/cargo-target/release/saviaos"

echo "==> [${TARGET_ARCH}] [3/4] Injetando preseeds nos initrds e montando payload /savia..."
mkdir -p "${WORK}/initrd-patch" "${WORK}/savia-payload/icons/menu" "${WORK}/savia-payload/icons/mcp" "${WORK}/savia-payload/catalog" "${WORK}/savia-payload/wallpapers" "${WORK}/savia-payload/desktop" "${WORK}/savia-payload/labwc" "${WORK}/savia-payload/systemd" "${WORK}/grub"

cp "${REPO_DIR}/os/installer/preseed-pc.cfg" "${WORK}/initrd-patch/preseed-pc.cfg"
cp "${REPO_DIR}/os/installer/preseed-auto.cfg" "${WORK}/initrd-patch/preseed-auto.cfg"

(cd "${WORK}/initrd-patch" && printf 'preseed-pc.cfg\npreseed-auto.cfg\n' | cpio -H newc -o --quiet | gzip -9) > "${WORK}/preseed.cpio.gz"

xorriso -osirrox on -indev "$BASE_ISO" \
  -extract "/${INSTALL_SUB}/gtk/initrd.gz" "${WORK}/gtk-initrd.gz" \
  -extract "/${INSTALL_SUB}/initrd.gz" "${WORK}/cli-initrd.gz" >/dev/null 2>&1
chmod 0644 "${WORK}/gtk-initrd.gz" "${WORK}/cli-initrd.gz"

cat "${WORK}/preseed.cpio.gz" >> "${WORK}/gtk-initrd.gz"
cat "${WORK}/preseed.cpio.gz" >> "${WORK}/cli-initrd.gz"

# Payload completo Savia 0.1
cp "$SAVIAOS_BIN" "${WORK}/savia-payload/saviaos"
chmod 0755 "${WORK}/savia-payload/saviaos"
for f in install-savia.sh savia-hud savia-topbar savia-dock savia-theme savia-launchpad savia-update savia-notifyd savia-ui-server.py; do
  cp "${REPO_DIR}/os/installer/${f}" "${WORK}/savia-payload/${f}"
  chmod 0755 "${WORK}/savia-payload/${f}"
done
printf '%s\n' "${SAVIAOS_VERSION}" > "${WORK}/savia-payload/VERSION"
cp "${REPO_DIR}/os/systemd/saviaos-updater.service" "${REPO_DIR}/os/systemd/saviaos-updater.timer" "${REPO_DIR}/os/systemd/savia-ui-server.service" "${WORK}/savia-payload/systemd/"
for f in savia_orchestrator.py savia_mcp.py savia_i18n.py savia_inbox.py savia-shell.html savia-settings.html savia-files.html savia-docs.html savia-tasks.html savia-inbox.html models-catalog.json waybar-topbar.jsonc waybar-topbar.css fuzzel.ini; do
  cp "${REPO_DIR}/os/installer/${f}" "${WORK}/savia-payload/${f}"
done
cp "${REPO_DIR}/catalog/models.json" "${WORK}/savia-payload/catalog/models.json"
cp "${REPO_DIR}/os/installer/icons/"*.svg "${WORK}/savia-payload/icons/"
cp "${REPO_DIR}/os/installer/icons/menu/"*.svg "${WORK}/savia-payload/icons/menu/"
[ -d "${REPO_DIR}/os/installer/icons/mcp" ] && cp "${REPO_DIR}/os/installer/icons/mcp/"*.svg "${WORK}/savia-payload/icons/mcp/" || true
cp "${REPO_DIR}/os/installer/wallpapers/wallpaper-dark.png" "${WORK}/savia-payload/wallpapers/"
cp "${REPO_DIR}/os/installer/wallpapers/wallpaper-light.png" "${WORK}/savia-payload/wallpapers/"
cp "${REPO_DIR}/os/installer/desktop/"*.desktop "${WORK}/savia-payload/desktop/"
cp "${REPO_DIR}/os/installer/labwc/rc.xml" "${REPO_DIR}/os/installer/labwc/menu.xml" "${REPO_DIR}/os/installer/labwc/themerc" "${WORK}/savia-payload/labwc/"
cp "${REPO_DIR}/os/installer/labwc/autostart" "${WORK}/savia-payload/labwc/autostart"
chmod 0755 "${WORK}/savia-payload/labwc/autostart"

# Menu GRUB (UEFI) — modo PC seguro como padrão + modo VM automático + modo vídeo seguro
cat > "${WORK}/grub/grub.cfg" <<EOF
set menu_color_normal=white/black
set menu_color_highlight=black/light-red
set default=0
set timeout=6

insmod gzio

menuentry "Instalar SaviaOS ${SAVIAOS_VERSION} (PC / Notebook - Escolher Disco e Wi-Fi)" {
    set background_color=black
    linux  /${INSTALL_SUB}/vmlinuz auto=true priority=high preseed/file=/preseed-pc.cfg --- quiet
    initrd /${INSTALL_SUB}/gtk/initrd.gz
}

menuentry "Instalar SaviaOS ${SAVIAOS_VERSION} (Automatico - VM / Disco Dedicado)" {
    set background_color=black
    linux  /${INSTALL_SUB}/vmlinuz auto=true priority=critical preseed/file=/preseed-auto.cfg console=tty0 fb=false --- console=tty0
    initrd /${INSTALL_SUB}/initrd.gz
}

menuentry "Instalar SaviaOS ${SAVIAOS_VERSION} (PC / Notebook - Modo Seguro Video nomodeset)" {
    set background_color=black
    linux  /${INSTALL_SUB}/vmlinuz auto=true priority=high preseed/file=/preseed-pc.cfg nomodeset --- quiet
    initrd /${INSTALL_SUB}/gtk/initrd.gz
}

menuentry "Instalar SaviaOS ${SAVIAOS_VERSION} (Modo Texto CLI)" {
    set background_color=black
    linux  /${INSTALL_SUB}/vmlinuz auto=true priority=high preseed/file=/preseed-pc.cfg --- quiet
    initrd /${INSTALL_SUB}/initrd.gz
}
EOF

XORRISO_EXTRA=()
if [[ "$TARGET_ARCH" == "amd64" ]]; then
  mkdir -p "${WORK}/isolinux"
  cat > "${WORK}/isolinux/isolinux.cfg" <<EOF
DEFAULT savia-pc
TIMEOUT 60
PROMPT 0

LABEL savia-pc
  MENU LABEL Instalar SaviaOS ${SAVIAOS_VERSION} (PC / Notebook - Escolher Disco e Wi-Fi)
  KERNEL /${INSTALL_SUB}/vmlinuz
  APPEND initrd=/${INSTALL_SUB}/gtk/initrd.gz auto=true priority=high preseed/file=/preseed-pc.cfg --- quiet

LABEL savia-auto
  MENU LABEL Instalar SaviaOS ${SAVIAOS_VERSION} (Automatico - VM / Disco Dedicado)
  KERNEL /${INSTALL_SUB}/vmlinuz
  APPEND initrd=/${INSTALL_SUB}/initrd.gz auto=true priority=critical preseed/file=/preseed-auto.cfg --- quiet

LABEL savia-safe
  MENU LABEL Instalar SaviaOS ${SAVIAOS_VERSION} (Modo Seguro Video - nomodeset)
  KERNEL /${INSTALL_SUB}/vmlinuz
  APPEND initrd=/${INSTALL_SUB}/gtk/initrd.gz auto=true priority=high preseed/file=/preseed-pc.cfg nomodeset --- quiet
EOF
  XORRISO_EXTRA+=(-update "${WORK}/isolinux/isolinux.cfg" /isolinux/isolinux.cfg)
fi

echo "==> [${TARGET_ARCH}] [4/4] Remasterizando ISO bootável: ${OUT_ISO}..."
rm -f "$OUT_ISO"
xorriso \
  -indev "$BASE_ISO" \
  -outdev "$OUT_ISO" \
  -volid "$VOLID" \
  -update "${WORK}/gtk-initrd.gz" "/${INSTALL_SUB}/gtk/initrd.gz" \
  -update "${WORK}/cli-initrd.gz" "/${INSTALL_SUB}/initrd.gz" \
  -update "${WORK}/grub/grub.cfg" /boot/grub/grub.cfg \
  "${XORRISO_EXTRA[@]}" \
  -map "${WORK}/savia-payload" /savia \
  -boot_image any replay \
  -commit >/dev/null 2>&1

ls -lh "$OUT_ISO"
echo "==> ISO SaviaOS ${SAVIAOS_VERSION} (${TARGET_ARCH}) pronta: ${OUT_ISO}"
