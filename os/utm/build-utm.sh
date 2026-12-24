#!/usr/bin/env bash
# Constrói a VM pré-instalada pronta para boot imediato no UTM 4.x: os/utm/SaviaOS.utm
# Personaliza o rootfs Debian 13 ARM64 diretamente em chroot (zero cloud-init, zero tela azul,
# zero espera no 1o boot): sobe direto no Wayland (Sway) + SaviaOS Shell + SSH (localhost:2222).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
BASE_IMG="${SCRIPT_DIR}/debian-13-generic-arm64.qcow2"
BASE_URL="https://cloud.debian.org/images/cloud/trixie/latest/debian-13-generic-arm64.qcow2"
EXPECTED_SHA512="659b0c994ed75fc74aeeb1b199b25c584caac2128726546343165e9b5bf5598f838cd6ed72c0a8114498722b796bb5cb3b39fce2a7c435f7f431b3ba03b10a9d"

BUNDLE="${SCRIPT_DIR}/SaviaOS.utm"
DATA_DIR="${BUNDLE}/Data"

if [[ ! -f "$BASE_IMG" ]]; then
  echo "==> [1/4] Baixando imagem oficial Debian 13 Generic ARM64..."
  curl -fL --retry 3 -C - -o "$BASE_IMG" "$BASE_URL"
fi

echo "==> Verificando SHA512 da imagem oficial Debian 13..."
echo "${EXPECTED_SHA512}  ${BASE_IMG}" | shasum -a 512 -c -

echo "==> [2/4] Compilando saviaos (ARM64) e pré-instalando Wayland/SaviaOS no rootfs (chroot)..."
rm -rf "$BUNDLE"
mkdir -p "$DATA_DIR"

docker run --rm --privileged --platform linux/arm64 \
  -v "${REPO_DIR}:/work" \
  debian:trixie-slim bash -c '
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends qemu-utils parted gdisk e2fsprogs rustc cargo python3 >/dev/null

WORK="$(mktemp -d)"
MNT="/mnt/saviaos-root"
DEV=""
cleanup() {
  umount -lf "${MNT}/dev/pts" "${MNT}/dev" "${MNT}/proc" "${MNT}/sys" 2>/dev/null || true
  umount -lf "$MNT" 2>/dev/null || true
  [[ -n "$DEV" ]] && losetup -d "$DEV" 2>/dev/null || true
  rm -rf "$WORK"
}
trap cleanup EXIT

echo "  -> Compilando binário Rust nativo Linux ARM64..."
CARGO_TARGET_DIR="${WORK}/target" cargo build --release --manifest-path /work/Cargo.toml

echo "  -> Expandindo disco para 10 GB..."
qemu-img convert -f qcow2 -O raw /work/os/utm/debian-13-generic-arm64.qcow2 "${WORK}/saviaos.raw"
truncate -s 10G "${WORK}/saviaos.raw"
sgdisk -e "${WORK}/saviaos.raw" >/dev/null
parted -s "${WORK}/saviaos.raw" resizepart 1 100%

OFFSET=$((262144 * 512))
DEV="$(losetup -f --show -o "$OFFSET" "${WORK}/saviaos.raw")"
e2fsck -fy "$DEV" >/dev/null 2>&1 || true
# Deixa folga para a tabela GPT de backup no fim do disco (evita superblock > partição)
resize2fs "$DEV" 9500M >/dev/null

mkdir -p "$MNT"
mount "$DEV" "$MNT"
mount --bind /dev "${MNT}/dev"
mount --bind /dev/pts "${MNT}/dev/pts"
mount -t proc proc "${MNT}/proc"
mount -t sysfs sysfs "${MNT}/sys"
rm -f "${MNT}/etc/resolv.conf"
cp /etc/resolv.conf "${MNT}/etc/resolv.conf"

# Copia binário e configs do Savia OS (baseado em Debian 13) para dentro do rootfs
install -m 0755 "${WORK}/target/release/saviaos" "${MNT}/usr/local/bin/saviaos"
ln -sf /usr/local/bin/saviaos "${MNT}/usr/local/bin/savia"
install -m 0755 /work/os/installer/savia-hud "${MNT}/usr/local/bin/savia-hud"
install -m 0755 /work/os/installer/savia-topbar "${MNT}/usr/local/bin/savia-topbar"
install -m 0755 /work/os/installer/savia-dock "${MNT}/usr/local/bin/savia-dock"
install -m 0755 /work/os/installer/savia-theme "${MNT}/usr/local/bin/savia-theme"
install -m 0755 /work/os/installer/savia-launchpad "${MNT}/usr/local/bin/savia-launchpad"
mkdir -p "${MNT}/usr/local/share/saviaos/icons/menu" "${MNT}/usr/local/share/saviaos/catalog" "${MNT}/etc/systemd/network" "${MNT}/etc/ssh/sshd_config.d"
cp /work/os/installer/icons/*.svg "${MNT}/usr/local/share/saviaos/icons/"
cp /work/os/installer/icons/menu/*.svg "${MNT}/usr/local/share/saviaos/icons/menu/"
mkdir -p "${MNT}/usr/share/pixmaps" "${MNT}/usr/share/icons/hicolor/scalable/apps"
cp /work/os/installer/icons/savia.svg "${MNT}/usr/share/pixmaps/savia.svg"
cp /work/os/installer/icons/savia.svg "${MNT}/usr/share/icons/hicolor/scalable/apps/savia.svg"
cp /work/catalog/models.json "${MNT}/usr/local/share/saviaos/catalog/models.json"
cp /work/os/installer/savia-shell.html "${MNT}/usr/local/share/saviaos/index.html"
cp /work/os/installer/savia-settings.html "${MNT}/usr/local/share/saviaos/settings.html"
cp /work/os/installer/savia-files.html "${MNT}/usr/local/share/saviaos/files.html"
cp /work/os/installer/savia-docs.html "${MNT}/usr/local/share/saviaos/docs.html"
cp /work/os/installer/desktop/*.desktop "${MNT}/usr/share/applications/" 2>/dev/null || true
cp /work/os/installer/models-catalog.json "${MNT}/usr/local/share/saviaos/models-catalog.json"
install -m 0755 /work/os/installer/savia-ui-server.py "${MNT}/usr/local/share/saviaos/savia-ui-server.py"
cp /work/os/installer/wallpapers/wallpaper-dark.png "${MNT}/usr/local/share/saviaos/wallpaper-dark.png"
cp /work/os/installer/wallpapers/wallpaper-light.png "${MNT}/usr/local/share/saviaos/wallpaper-light.png"
cp /work/os/installer/wallpapers/wallpaper-dark.png "${MNT}/usr/local/share/saviaos/wallpaper.png"

cat > "${MNT}/usr/local/bin/savia-session" << "EOF"
#!/bin/sh
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
mkdir -p "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
export WLR_NO_HARDWARE_CURSORS=1
export WLR_RENDERER_ALLOW_SOFTWARE=1
export MOZ_ENABLE_WAYLAND=1
exec labwc >/tmp/labwc.log 2>&1
EOF
chmod 0755 "${MNT}/usr/local/bin/savia-session"

# Rede DHCP automática (systemd-networkd)
cat > "${MNT}/etc/systemd/network/20-wired.network" << "EOF"
[Match]
Name=en* eth*

[Network]
DHCP=yes
EOF

# SSH com senha liberado para acesso local (127.0.0.1:2222)
cat > "${MNT}/etc/ssh/sshd_config.d/99-saviaos.conf" << "EOF"
PasswordAuthentication yes
KbdInteractiveAuthentication yes
EOF

echo "savia" > "${MNT}/etc/hostname"
cat > "${MNT}/etc/hosts" << "EOF"
127.0.0.1 localhost
127.0.1.1 savia saviaos
::1 localhost ip6-localhost ip6-loopback
EOF

cat > "${MNT}/etc/os-release" << "EOF"
PRETTY_NAME="Savia 0.1 (Baseado em Debian 13)"
NAME="Savia"
VERSION_ID="0.1"
VERSION="0.1 (Base Debian 13 trixie)"
VERSION_CODENAME=trixie
DEBIAN_VERSION_FULL=13.8
ID=savia
ID_LIKE=debian
LOGO=savia
ANSI_COLOR="1;36"
HOME_URL="https://savia.os"
EOF
cp "${MNT}/etc/os-release" "${MNT}/usr/lib/os-release"
printf "Savia 0.1 (Baseado em Debian 13) \\n \\l\n\n" > "${MNT}/etc/issue"
printf "Savia 0.1 (Baseado em Debian 13)\n" > "${MNT}/etc/issue.net"

mkdir -p "${MNT}/etc/cloud"
touch "${MNT}/etc/cloud/cloud-init.disabled"

echo "  -> Instalando Wayland (Sway), Mesa, PipeWire, Firefox, Bubblewrap e Podman no chroot..."
chroot "$MNT" /bin/bash -c "
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  sudo curl git ca-certificates openssh-server \
  pipewire pipewire-audio wireplumber \
  bubblewrap podman python3 pandoc \
  swaybg labwc waybar foot wl-clipboard xdg-desktop-portal-wlr \
  seatd dbus-user-session libpam-systemd \
  libegl-mesa0 libgl1-mesa-dri libgles2 xwayland \
  python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0 gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1 \
  libayatana-appindicator3-1 librsvg2-common fuzzel pcmanfm adwaita-icon-theme papirus-icon-theme wlrctl \
  flatpak chromium chromium-l10n evince aria2 xdg-utils greetd fonts-dejavu-core fonts-inter fonts-jetbrains-mono
update-alternatives --set x-www-browser /usr/bin/chromium 2>/dev/null || true

curl -fsSL -o /tmp/artcraft.deb https://github.com/storytold/craft-launcher/releases/download/v0.21.1/artcraft-launcher-0.21.1-linux-aarch64.deb
apt-get install -y -qq /tmp/artcraft.deb
rm -f /tmp/artcraft.deb
[ -f /usr/local/share/saviaos/icons/artcraft.svg ] || cp /usr/share/icons/hicolor/scalable/apps/ai.storyteller.artcraft-launcher.svg /usr/local/share/saviaos/icons/artcraft.svg 2>/dev/null || true

id -u saviaos >/dev/null 2>&1 || useradd -m -s /bin/bash -G sudo,video,input,render,audio saviaos
usermod -aG _seatd saviaos 2>/dev/null || true
echo saviaos:saviaos | chpasswd
echo \"saviaos ALL=(ALL) NOPASSWD:ALL\" > /etc/sudoers.d/saviaos
chmod 0440 /etc/sudoers.d/saviaos

ssh-keygen -A
systemctl disable getty@tty1 cloud-init cloud-init-local cloud-config cloud-final 2>/dev/null || true
systemctl enable systemd-networkd systemd-resolved ssh seatd greetd

ln -sf /usr/share/zoneinfo/America/Sao_Paulo /etc/localtime
apt-get clean
rm -rf /var/lib/apt/lists/*
"

mkdir -p \
  "${MNT}/etc/greetd" \
  "${MNT}/etc/chromium.d" \
  "${MNT}/home/savia/.config/labwc" \
  "${MNT}/home/savia/.config/waybar" \
  "${MNT}/home/savia/.config/fuzzel" \
  "${MNT}/home/savia/.config/foot" \
  "${MNT}/home/savia/.config/gtk-3.0" \
  "${MNT}/home/savia/.config/gtk-4.0" \
  "${MNT}/home/savia/.config/pcmanfm/default" \
  "${MNT}/home/savia/.config/libfm" \
  "${MNT}/home/savia/.local/share/themes/SaviaOS/openbox-3" \
  "${MNT}/home/savia/Documentos" \
  "${MNT}/home/savia/Downloads"
cp /work/os/installer/greetd.toml "${MNT}/etc/greetd/config.toml"
printf "export CHROMIUM_FLAGS=\"\$CHROMIUM_FLAGS --ozone-platform=wayland --disable-gpu --disable-gpu-compositing --no-first-run --lang=pt-BR\"\n" > "${MNT}/etc/chromium.d/99-saviaos"
cp /work/os/installer/labwc/rc.xml /work/os/installer/labwc/menu.xml "${MNT}/home/savia/.config/labwc/"
install -m 0755 /work/os/installer/labwc/autostart "${MNT}/home/savia/.config/labwc/autostart"
cp /work/os/installer/labwc/themerc "${MNT}/home/savia/.local/share/themes/SaviaOS/openbox-3/"
cp /work/os/installer/waybar-topbar.jsonc "${MNT}/home/savia/.config/waybar/topbar.jsonc"
cp /work/os/installer/waybar-topbar.css "${MNT}/home/savia/.config/waybar/topbar.css"
cp /work/os/installer/fuzzel.ini "${MNT}/home/savia/.config/fuzzel/fuzzel.ini"
for d in gtk-3.0 gtk-4.0; do
  printf "[Settings]\ngtk-application-prefer-dark-theme=1\ngtk-icon-theme-name=Papirus-Dark\ngtk-font-name=Inter 10\ngtk-decoration-layout=:minimize,maximize,close\n" > "${MNT}/home/savia/.config/${d}/settings.ini"
done
printf "[main]\nfont=JetBrains Mono:size=10.5\npad=12x10\n\n[colors]\nbackground=111113\nforeground=e4e4e7\nselection-background=27272a\nselection-foreground=f4f4f5\n" > "${MNT}/home/savia/.config/foot/foot.ini"
cat > "${MNT}/home/savia/.config/gtk-3.0/gtk.css" << "EOF"
*:focus { outline: none; }
window, .background { background-color: #111113; color: #f4f4f5; }
toolbar, menubar, headerbar, .sidebar, paned > widget:first-child { background-color: #18181b; border-color: #26262a; }
treeview.view, iconview.view { background-color: #111113; color: #e4e4e7; }
treeview.view:selected, iconview.view:selected, row:selected { background-color: #27272a; color: #f4f4f5; }
entry { background-color: #161618; color: #f4f4f5; border: 1px solid #2e2e33; border-radius: 8px; padding: 5px 9px; }
combobox button.combo, combobox > box > button { background-color: #18181b; color: #f4f4f5; border: 1px solid #35353a; border-radius: 8px; padding: 5px 10px; box-shadow: none; background-image: none; }
combobox button.combo:hover, combobox > box > button:hover { background-color: #27272a; border-color: #e55935; }
menu, .menu, .context-menu, popover.background { background-color: #18181b; color: #f4f4f5; border: 1px solid #35353a; border-radius: 10px; padding: 4px; box-shadow: 0 12px 28px rgba(0,0,0,0.50); }
menu menuitem, .menu menuitem, popover modelbutton { border-radius: 7px; padding: 6px 10px; color: #e4e4e7; }
menu menuitem:hover, .menu menuitem:hover, popover modelbutton:hover { background-color: #27272a; color: #ffffff; }
EOF
cat > "${MNT}/home/savia/.config/gtk-4.0/gtk.css" << "EOF"
*:focus { outline: none; }
dropdown > button, combobox button.combo { background-color: #18181b; color: #f4f4f5; border: 1px solid #35353a; border-radius: 8px; padding: 5px 10px; box-shadow: none; }
dropdown > button:hover, combobox button.combo:hover { background-color: #27272a; border-color: #e55935; }
popover > contents, popover.menu > contents { background-color: #18181b; color: #f4f4f5; border: 1px solid #35353a; border-radius: 10px; padding: 4px; box-shadow: 0 12px 28px rgba(0,0,0,0.50); }
popover > arrow { background-color: #18181b; border: 1px solid #35353a; }
popover listview > row, popover list > row, popover modelbutton { border-radius: 7px; padding: 6px 10px; color: #e4e4e7; }
popover listview > row:hover, popover list > row:hover, popover modelbutton:hover, popover listview > row:selected { background-color: #27272a; color: #ffffff; }
EOF
printf "file:///home/savia/Documentos Documentos\nfile:///home/savia/Downloads Downloads\n" > "${MNT}/home/savia/.config/gtk-3.0/bookmarks"
cat > "${MNT}/home/savia/.config/pcmanfm/default/pcmanfm.conf" << "EOF"
[config]
bm_open_method=0

[ui]
always_show_tabs=0
side_pane_mode=places
view_mode=icon
show_hidden=0
toolbar=hidden;navigation;home;
show_statusbar=1
pathbar_mode_buttons=0
EOF
cat > "${MNT}/home/savia/.config/libfm/libfm.conf" << "EOF"
[config]
use_trash=1
advanced_mode=0
show_full_names=0

[places]
places_home=1
places_desktop=1
places_root=0
places_computer=0
places_trash=1
places_applications=1
EOF
chroot "$MNT" chown -R saviaos:saviaos /home/savia/.config /home/savia/.local /home/savia/Documentos /home/savia/Downloads
ln -sf /run/systemd/resolve/stub-resolv.conf "${MNT}/etc/resolv.conf"

# Garante console no display gráfico (tty0) no GRUB
if [[ -f "${MNT}/boot/grub/grub.cfg" ]]; then
  sed -i "s/console=ttyS0[^ ]*//g; s/console=ttyAMA0[^ ]*//g" "${MNT}/boot/grub/grub.cfg"
  sed -i "s|ro |ro console=tty0 |g" "${MNT}/boot/grub/grub.cfg"
fi

sync
umount -lf "${MNT}/dev/pts" "${MNT}/dev" "${MNT}/proc" "${MNT}/sys"
umount "$MNT"
losetup -d "$DEV"
DEV=""

echo "  -> Convertendo para qcow2..."
qemu-img convert -f raw -O qcow2 "${WORK}/saviaos.raw" /work/os/utm/SaviaOS.utm/Data/saviaos-disk.qcow2
'

echo "==> [3/4] Copiando efi_vars.fd do UTM e gerando SaviaOS.utm/config.plist..."
UTM_EFI_VARS="/Applications/UTM.app/Contents/Resources/qemu/edk2-arm-vars.fd"
if [[ -f "$UTM_EFI_VARS" ]]; then
  cp "$UTM_EFI_VARS" "${DATA_DIR}/efi_vars.fd"
  chmod 0644 "${DATA_DIR}/efi_vars.fd"
fi
if [[ -f "${ROOT}/os/installer/icons/savia-icon.png" ]]; then
  cp "${ROOT}/os/installer/icons/savia-icon.png" "${DATA_DIR}/savia-icon.png"
  chmod 0644 "${DATA_DIR}/savia-icon.png"
fi
VM_UUID="$(uuidgen)"
DISK_UUID="$(uuidgen)"

cat > "${BUNDLE}/config.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>Backend</key>
	<string>QEMU</string>
	<key>ConfigurationVersion</key>
	<integer>4</integer>
	<key>Display</key>
	<array>
		<dict>
			<key>DownscalingFilter</key>
			<string>Linear</string>
			<key>DynamicResolution</key>
			<true/>
			<key>Hardware</key>
			<string>virtio-ramfb</string>
			<key>NativeResolution</key>
			<false/>
			<key>UpscalingFilter</key>
			<string>Linear</string>
		</dict>
	</array>
	<key>Drive</key>
	<array>
		<dict>
			<key>Identifier</key>
			<string>${DISK_UUID}</string>
			<key>ImageName</key>
			<string>saviaos-disk.qcow2</string>
			<key>ImageType</key>
			<string>Disk</string>
			<key>Interface</key>
			<string>VirtIO</string>
			<key>InterfaceVersion</key>
			<integer>1</integer>
			<key>ReadOnly</key>
			<false/>
		</dict>
	</array>
	<key>Information</key>
	<dict>
		<key>Icon</key>
		<string>savia-icon.png</string>
		<key>IconCustom</key>
		<true/>
		<key>Name</key>
		<string>Savia 0.1</string>
		<key>Notes</key>
		<string>Savia 0.1 (Distribuição Linux baseada em Debian 13 ARM64 + Wayland + Rust Core). SSH: ssh -p 2222 saviaos@127.0.0.1 (senha: saviaos). Web Shell: http://127.0.0.1:7777</string>
		<key>UUID</key>
		<string>${VM_UUID}</string>
	</dict>
	<key>Input</key>
	<dict>
		<key>MaximumUsbShare</key>
		<integer>3</integer>
		<key>UsbBusSupport</key>
		<string>3.0</string>
		<key>UsbSharing</key>
		<false/>
	</dict>
	<key>Network</key>
	<array>
		<dict>
			<key>Hardware</key>
			<string>virtio-net-pci</string>
			<key>IsolateFromHost</key>
			<false/>
			<key>MacAddress</key>
			<string>52:54:00:A1:05:01</string>
			<key>Mode</key>
			<string>Emulated</string>
			<key>PortForward</key>
			<array>
				<dict>
					<key>GuestPort</key>
					<integer>22</integer>
					<key>HostAddress</key>
					<string>127.0.0.1</string>
					<key>HostPort</key>
					<integer>2222</integer>
					<key>Protocol</key>
					<string>TCP</string>
				</dict>
				<dict>
					<key>GuestPort</key>
					<integer>7777</integer>
					<key>HostAddress</key>
					<string>127.0.0.1</string>
					<key>HostPort</key>
					<integer>7777</integer>
					<key>Protocol</key>
					<string>TCP</string>
				</dict>
			</array>
		</dict>
	</array>
	<key>QEMU</key>
	<dict>
		<key>AdditionalArguments</key>
		<array/>
		<key>BalloonDevice</key>
		<false/>
		<key>DebugLog</key>
		<false/>
		<key>Hypervisor</key>
		<true/>
		<key>PS2Controller</key>
		<false/>
		<key>RNGDevice</key>
		<true/>
		<key>RTCLocalTime</key>
		<false/>
		<key>TPMDevice</key>
		<false/>
		<key>UEFIBoot</key>
		<true/>
	</dict>
	<key>Serial</key>
	<array/>
	<key>Sharing</key>
	<dict>
		<key>ClipboardSharing</key>
		<true/>
		<key>DirectoryShareMode</key>
		<string>VirtFS</string>
		<key>DirectoryShareReadOnly</key>
		<false/>
	</dict>
	<key>Sound</key>
	<array>
		<dict>
			<key>Hardware</key>
			<string>intel-hda</string>
		</dict>
	</array>
	<key>System</key>
	<dict>
		<key>Architecture</key>
		<string>aarch64</string>
		<key>CPU</key>
		<string>default</string>
		<key>CPUCount</key>
		<integer>4</integer>
		<key>CPUFlagsAdd</key>
		<array/>
		<key>CPUFlagsRemove</key>
		<array/>
		<key>ForceMulticore</key>
		<false/>
		<key>JITCacheSize</key>
		<integer>0</integer>
		<key>MemorySize</key>
		<integer>4096</integer>
		<key>Target</key>
		<string>virt</string>
	</dict>
</dict>
</plist>
EOF

echo "==> [4/4] Validando plist..."
plutil -lint "${BUNDLE}/config.plist"
ls -lh "${DATA_DIR}"
echo "==> Bundle pré-instalado pronto: ${BUNDLE}"
