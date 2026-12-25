#!/usr/bin/env bash
# Pós-instalação completa da distribuição Savia 0.1 (executada dentro do /target via in-target)
set -euo pipefail

exec > >(tee -a /var/log/savia-install.log) 2>&1
export DEBIAN_FRONTEND=noninteractive
PAYLOAD="/tmp/savia-payload"
SAVIA_VER="$(tr -d '[:space:]' < "${PAYLOAD}/VERSION" 2>/dev/null || echo '0.1.0')"

echo "==> [SaviaOS ${SAVIA_VER}] Iniciando pós-instalação..."

# 1. Garante repositórios contrib + non-free-firmware para Wi-Fi, áudio SOF e GPUs Intel/AMD
if [[ -f /etc/apt/sources.list ]]; then
  sed -i -E 's/^(deb(-src)?\s+\S+\s+\S+\s+main)(\s*)$/\1 contrib non-free non-free-firmware/g' /etc/apt/sources.list || true
fi
if [[ -f /etc/apt/sources.list.d/debian.sources ]]; then
  sed -i -E 's/^Components:\s*main$/Components: main contrib non-free non-free-firmware/g' /etc/apt/sources.list.d/debian.sources || true
fi

# 2. Detecta usuário principal criado pelo instalador (ou cria 'savia')
TARGET_USER=""
for cand in savia saviaos; do
  if id -u "$cand" >/dev/null 2>&1; then
    TARGET_USER="$cand"
    break
  fi
done
if [[ -z "$TARGET_USER" ]]; then
  TARGET_USER="$(awk -F: '$3 >= 1000 && $3 < 65000 && $7 !~ /nologin|false/ { print $1; exit }' /etc/passwd || true)"
fi
if [[ -z "$TARGET_USER" ]]; then
  useradd -m -s /bin/bash savia
  echo "savia:savia" | chpasswd
  TARGET_USER="savia"
fi
TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
echo "==> Usuário alvo: ${TARGET_USER} (${TARGET_HOME})"

# 3. Instala desktop Wayland (labwc), GTK4/WebKitGTK, áudio PipeWire, apps, rede/Wi-Fi e sandbox
apt-get update -qq || true
apt-get install -y -qq --no-install-recommends \
  sudo curl git ca-certificates openssh-server \
  network-manager wpasupplicant zstd ufw wireguard-tools avahi-daemon \
  pipewire pipewire-audio wireplumber \
  bubblewrap podman python3 pandoc shellcheck poppler-utils \
  swaybg labwc waybar foot wl-clipboard xdg-desktop-portal-wlr \
  seatd dbus-user-session libpam-systemd \
  libegl-mesa0 libgl1-mesa-dri libgles2 xwayland \
  python3-gi gir1.2-gtk-4.0 gir1.2-webkit-6.0 gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1 \
  libayatana-appindicator3-1 librsvg2-common fuzzel pcmanfm adwaita-icon-theme papirus-icon-theme wlrctl \
  flatpak chromium chromium-l10n evince aria2 xdg-utils greetd \
  fonts-dejavu-core fonts-inter fonts-jetbrains-mono

# Firmware e aceleração de hardware real (notebooks/PCs Intel e AMD — best-effort por pacote)
HW_PKGS=(
  firmware-linux-free
  firmware-iwlwifi
  firmware-realtek
  firmware-amd-graphics
  firmware-misc-nonfree
  mesa-vulkan-drivers
  mesa-va-drivers
  bluez
)
if [[ "$(dpkg --print-architecture)" == "amd64" ]]; then
  HW_PKGS+=(
    intel-microcode
    amd64-microcode
    firmware-intel-graphics
    firmware-intel-sound
    firmware-sof-signed
    intel-media-va-driver
  )
fi
for pkg in "${HW_PKGS[@]}"; do
  apt-get install -y -qq --no-install-recommends "$pkg" || true
done

update-alternatives --set x-www-browser /usr/bin/chromium 2>/dev/null || true

# 4. Instala binários, UI, ícones, wallpapers e atalhos .desktop da Savia
mkdir -p \
  /usr/local/bin \
  /usr/local/share/saviaos/icons/menu \
  /usr/local/share/saviaos/icons/mcp \
  /usr/local/share/saviaos/catalog \
  /usr/share/applications \
  /etc/greetd \
  /etc/chromium.d

install -m 0755 "${PAYLOAD}/saviaos" /usr/local/bin/saviaos
ln -sf /usr/local/bin/saviaos /usr/local/bin/savia
install -m 0755 "${PAYLOAD}/savia-hud" /usr/local/bin/savia-hud
install -m 0755 "${PAYLOAD}/savia-topbar" /usr/local/bin/savia-topbar
install -m 0755 "${PAYLOAD}/savia-dock" /usr/local/bin/savia-dock
install -m 0755 "${PAYLOAD}/savia-theme" /usr/local/bin/savia-theme
install -m 0755 "${PAYLOAD}/savia-launchpad" /usr/local/bin/savia-launchpad
install -m 0755 "${PAYLOAD}/savia-update" /usr/local/bin/savia-update
[ -f "${PAYLOAD}/savia-notifyd" ] && install -m 0755 "${PAYLOAD}/savia-notifyd" /usr/local/bin/savia-notifyd || true
if [[ -f "${PAYLOAD}/VERSION" ]]; then
  install -m 0644 "${PAYLOAD}/VERSION" /etc/saviaos-version
  install -m 0644 "${PAYLOAD}/VERSION" /usr/local/share/saviaos/VERSION
fi
if [[ -d "${PAYLOAD}/systemd" ]]; then
  install -m 0644 "${PAYLOAD}/systemd/saviaos-updater.service" /etc/systemd/system/saviaos-updater.service
  install -m 0644 "${PAYLOAD}/systemd/saviaos-updater.timer" /etc/systemd/system/saviaos-updater.timer
  if [[ -f "${PAYLOAD}/systemd/savia-ui-server.service" ]]; then
    mkdir -p /etc/systemd/user
    install -m 0644 "${PAYLOAD}/systemd/savia-ui-server.service" /etc/systemd/user/savia-ui-server.service
  fi
fi
printf '{"auto_update": false, "channel": "stable"}\n' > /etc/saviaos-updater.json
chmod 0644 /etc/saviaos-updater.json
mkdir -p /etc/sudoers.d
cat > /etc/sudoers.d/saviaos-updater <<'EOF'
# Permite atualizar o SaviaOS via Ajustes -> Sistema sem exigir senha interativa
%sudo ALL=(root) NOPASSWD: /usr/local/bin/savia-update
EOF
chmod 0440 /etc/sudoers.d/saviaos-updater

install -m 0755 "${PAYLOAD}/savia-ui-server.py" /usr/local/share/saviaos/savia-ui-server.py
for mod in savia_orchestrator.py savia_mcp.py savia_i18n.py savia_inbox.py; do
  [ -f "${PAYLOAD}/${mod}" ] && install -m 0644 "${PAYLOAD}/${mod}" "/usr/local/share/saviaos/${mod}" || true
done
install -m 0644 "${PAYLOAD}/savia-shell.html" /usr/local/share/saviaos/index.html
install -m 0644 "${PAYLOAD}/savia-settings.html" /usr/local/share/saviaos/settings.html
install -m 0644 "${PAYLOAD}/savia-files.html" /usr/local/share/saviaos/files.html
install -m 0644 "${PAYLOAD}/savia-docs.html" /usr/local/share/saviaos/docs.html
[ -f "${PAYLOAD}/savia-tasks.html" ] && install -m 0644 "${PAYLOAD}/savia-tasks.html" /usr/local/share/saviaos/tasks.html || true
[ -f "${PAYLOAD}/savia-inbox.html" ] && install -m 0644 "${PAYLOAD}/savia-inbox.html" /usr/local/share/saviaos/inbox.html || true
install -m 0644 "${PAYLOAD}/models-catalog.json" /usr/local/share/saviaos/models-catalog.json
install -m 0644 "${PAYLOAD}/catalog/models.json" /usr/local/share/saviaos/catalog/models.json

cp "${PAYLOAD}"/icons/*.svg /usr/local/share/saviaos/icons/
if [[ -d "${PAYLOAD}/icons/menu" ]]; then
  cp "${PAYLOAD}"/icons/menu/*.svg /usr/local/share/saviaos/icons/menu/
fi
if [[ -d "${PAYLOAD}/icons/mcp" ]]; then
  cp "${PAYLOAD}"/icons/mcp/*.svg /usr/local/share/saviaos/icons/mcp/
fi

install -m 0644 "${PAYLOAD}/wallpapers/wallpaper-dark.png" /usr/local/share/saviaos/wallpaper-dark.png
install -m 0644 "${PAYLOAD}/wallpapers/wallpaper-light.png" /usr/local/share/saviaos/wallpaper-light.png
install -m 0644 "${PAYLOAD}/wallpapers/wallpaper-dark.png" /usr/local/share/saviaos/wallpaper.png

if [[ -d "${PAYLOAD}/desktop" ]]; then
  cp "${PAYLOAD}"/desktop/*.desktop /usr/share/applications/
fi

# 5. Sessão Wayland Savia (hardware GPU quando disponível, software fallback seguro em VM)
cat > /usr/local/bin/savia-session <<'EOF'
#!/bin/sh
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
mkdir -p "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
export WLR_RENDERER_ALLOW_SOFTWARE=1
export MOZ_ENABLE_WAYLAND=1
if [ ! -e /dev/dri/renderD128 ]; then
  export WLR_NO_HARDWARE_CURSORS=1
fi
exec labwc >/tmp/labwc.log 2>&1
EOF
chmod 0755 /usr/local/bin/savia-session

cat > /etc/chromium.d/99-savia <<'EOF'
export CHROMIUM_FLAGS="$CHROMIUM_FLAGS --ozone-platform=wayland --no-first-run --lang=pt-BR"
if [ ! -e /dev/dri/renderD128 ]; then
  export CHROMIUM_FLAGS="$CHROMIUM_FLAGS --disable-gpu --disable-gpu-compositing"
fi
EOF

# 6. Auto-login Wayland via greetd para o usuário criado
cat > /etc/greetd/config.toml <<EOF
[terminal]
vt = 1

[default_session]
command = "/usr/local/bin/savia-session"
user = "${TARGET_USER}"
EOF

# 7. Permissões de grupo do usuário
for grp in sudo video input render audio _seatd netdev; do
  getent group "$grp" >/dev/null 2>&1 && usermod -aG "$grp" "$TARGET_USER" || true
done

# 8. Configurações do ambiente gráfico (labwc, GTK3/GTK4 Terracota, foot, pcmanfm, MIME)
mkdir -p \
  "${TARGET_HOME}/.config/saviaos" \
  "${TARGET_HOME}/.config/labwc" \
  "${TARGET_HOME}/.config/waybar" \
  "${TARGET_HOME}/.config/fuzzel" \
  "${TARGET_HOME}/.config/foot" \
  "${TARGET_HOME}/.config/gtk-3.0" \
  "${TARGET_HOME}/.config/gtk-4.0" \
  "${TARGET_HOME}/.config/pcmanfm/default" \
  "${TARGET_HOME}/.config/libfm" \
  "${TARGET_HOME}/.local/share/themes/SaviaOS/openbox-3" \
  "${TARGET_HOME}/Documentos" \
  "${TARGET_HOME}/Downloads"

printf '{"theme": "dark"}\n' > "${TARGET_HOME}/.config/saviaos/theme.json"
cp "${PAYLOAD}/labwc/rc.xml" "${PAYLOAD}/labwc/menu.xml" "${TARGET_HOME}/.config/labwc/"
install -m 0755 "${PAYLOAD}/labwc/autostart" "${TARGET_HOME}/.config/labwc/autostart"
cp "${PAYLOAD}/labwc/themerc" "${TARGET_HOME}/.local/share/themes/SaviaOS/openbox-3/"
cp "${PAYLOAD}/waybar-topbar.jsonc" "${TARGET_HOME}/.config/waybar/topbar.jsonc"
cp "${PAYLOAD}/waybar-topbar.css" "${TARGET_HOME}/.config/waybar/topbar.css"
cp "${PAYLOAD}/fuzzel.ini" "${TARGET_HOME}/.config/fuzzel/fuzzel.ini"

for d in gtk-3.0 gtk-4.0; do
  cat > "${TARGET_HOME}/.config/${d}/settings.ini" <<'EOF'
[Settings]
gtk-application-prefer-dark-theme=1
gtk-icon-theme-name=Papirus-Dark
gtk-font-name=Inter 10
gtk-decoration-layout=:minimize,maximize,close
EOF
done

cat > "${TARGET_HOME}/.config/gtk-3.0/gtk.css" <<'EOF'
*:focus { outline: none; }
window.background:not(.popup):not(.csd) { background-color: #111113; color: #f4f4f5; }
window.popup, window.popup.background, window.csd.popup, decoration { background-color: transparent; background-image: none; border: none; box-shadow: none; }
tooltip, tooltip.background { background-color: rgba(24,24,27,0.96); color: #f4f4f5; border: 1px solid #35353a; border-radius: 8px; }
toolbar, menubar, headerbar, .sidebar, paned > widget:first-child { background-color: #18181b; border-color: #26262a; }
treeview.view, iconview.view { background-color: #111113; color: #e4e4e7; }
treeview.view:selected, iconview.view:selected, row:selected { background-color: #27272a; color: #f4f4f5; }
entry { background-color: #161618; color: #f4f4f5; border: 1px solid #2e2e33; border-radius: 8px; padding: 5px 9px; }
combobox button.combo, combobox > box > button { background-color: #18181b; color: #f4f4f5; border: 1px solid #35353a; border-radius: 8px; padding: 5px 10px; box-shadow: none; background-image: none; }
combobox button.combo:hover, combobox > box > button:hover { background-color: #27272a; border-color: #e55935; }
menu, .menu, .context-menu, popover.background { background-color: #18181b; background-image: none; color: #f4f4f5; border: 1px solid #35353a; border-radius: 10px; padding: 4px; box-shadow: none; }
menu menuitem, .menu menuitem, popover modelbutton { border-radius: 7px; padding: 6px 10px; color: #e4e4e7; }
menu menuitem:hover, .menu menuitem:hover, popover modelbutton:hover { background-color: #27272a; color: #ffffff; }
EOF

cat > "${TARGET_HOME}/.config/gtk-4.0/gtk.css" <<'EOF'
*:focus { outline: none; }
dropdown > button, combobox button.combo { background-color: #18181b; color: #f4f4f5; border: 1px solid #35353a; border-radius: 8px; padding: 5px 10px; box-shadow: none; }
dropdown > button:hover, combobox button.combo:hover { background-color: #27272a; border-color: #e55935; }
popover > contents, popover.menu > contents { background-color: #18181b; color: #f4f4f5; border: 1px solid #35353a; border-radius: 10px; padding: 4px; box-shadow: 0 12px 28px rgba(0,0,0,0.50); }
popover > arrow { background-color: #18181b; border: 1px solid #35353a; }
popover listview > row, popover list > row, popover modelbutton { border-radius: 7px; padding: 6px 10px; color: #e4e4e7; }
popover listview > row:hover, popover list > row:hover, popover modelbutton:hover, popover listview > row:selected { background-color: #27272a; color: #ffffff; }
EOF

cat > "${TARGET_HOME}/.config/foot/foot.ini" <<'EOF'
[main]
font=JetBrains Mono:size=10.5
pad=12x10

[colors]
background=111113
foreground=e4e4e7
selection-background=27272a
selection-foreground=f4f4f5
EOF

cat > "${TARGET_HOME}/.config/gtk-3.0/bookmarks" <<EOF
file://${TARGET_HOME}/Documentos Documentos
file://${TARGET_HOME}/Downloads Downloads
EOF

cat > "${TARGET_HOME}/.config/mimeapps.list" <<'EOF'
[Default Applications]
text/markdown=savia-docs.desktop
text/plain=savia-docs.desktop
text/csv=savia-docs.desktop
text/tab-separated-values=savia-docs.desktop
application/json=savia-docs.desktop
application/vnd.openxmlformats-officedocument.wordprocessingml.document=savia-docs.desktop
application/pdf=org.gnome.Evince.desktop
EOF

chown -R "${TARGET_USER}:${TARGET_USER}" "${TARGET_HOME}/.config" "${TARGET_HOME}/.local" "${TARGET_HOME}/Documentos" "${TARGET_HOME}/Downloads"

# 9. Motor LLM local (Ollama) + pull best-effort de modelo leve (qwen2.5:1.5b) para uso 100% offline no 1º boot
curl -fsSL https://ollama.com/install.sh | sh || true
systemctl enable ollama 2>/dev/null || true
if command -v ollama >/dev/null 2>&1; then
  FREE_MB="$(df -Pm / | awk 'NR==2 {print $4}' 2>/dev/null || echo 0)"
  if [[ "${FREE_MB:-0}" -ge 4096 ]]; then
    (OLLAMA_HOST=127.0.0.1:11434 ollama serve >/dev/null 2>&1 &
     OPID=$!
     for _ in $(seq 1 20); do
       curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
       sleep 0.5
     done
     timeout 240 ollama pull qwen2.5:1.5b >/dev/null 2>&1 || true
     kill "$OPID" 2>/dev/null || true) || true
  fi
fi

# 10. Firewall padrão (deny-incoming para segurança em Wi-Fi público; libera Mesh TLS e RPC apenas sobre overlays VPN)
if command -v ufw >/dev/null 2>&1; then
  ufw --force default deny incoming || true
  ufw --force default allow outgoing || true
  ufw allow in on tailscale0 to any port 7778 proto tcp || true
  ufw allow in on wg0 to any port 7778 proto tcp || true
  ufw allow in on tailscale0 to any port 50052 proto tcp || true
  ufw allow in on wg0 to any port 50052 proto tcp || true
  ufw --force enable || true
fi

# 11. Flathub e serviços systemd (SSH desativado por padrão em uso pessoal — ativável em Ajustes)
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo || true
systemctl disable getty@tty1 ssh 2>/dev/null || true
systemctl enable NetworkManager avahi-daemon ufw seatd greetd saviaos-updater.timer 2>/dev/null || true

apt-get clean
rm -rf /var/lib/apt/lists/* "${PAYLOAD}"
echo "==> [SaviaOS ${SAVIA_VER}] Pós-instalação concluída com sucesso!"
