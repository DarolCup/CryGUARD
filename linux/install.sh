#!/usr/bin/env bash
# Arch-based installer. Build as the caller; use sudo only for system changes.
set -Eeuo pipefail

if [[ ${1:-} == --help ]]; then
    echo 'Usage: bash install.sh [--no-start]'
    echo 'Install on Arch/CachyOS/EndeavourOS/Manjaro. Default: start protection and tray.'
    exit 0
fi
if [[ $# -gt 1 || ( $# -eq 1 && $1 != --no-start ) ]]; then
    echo 'Unknown option; use --help' >&2
    exit 2
fi
if (( EUID == 0 )); then
    echo 'Run as your regular desktop user, without sudo. makepkg cannot run as root.' >&2
    exit 1
fi
if [[ ! -r /etc/os-release ]]; then
    echo '/etc/os-release is missing' >&2
    exit 1
fi
. /etc/os-release
if [[ ${ID:-} != arch && " ${ID_LIKE:-} " != *' arch '* ]]; then
    echo 'Supported: Arch-based distributions (CachyOS, Arch, EndeavourOS, Manjaro).' >&2
    exit 1
fi
if [[ ! -d /run/systemd/system ]]; then
    echo 'A running systemd system is required.' >&2
    exit 1
fi
for binary in sudo pacman; do
    command -v "$binary" >/dev/null || { echo "$binary is required" >&2; exit 1; }
done

cryguard_install_dir=$(mktemp -d -t cryguard-install.XXXXXXXX)
trap 'rm -rf -- "$cryguard_install_dir"' EXIT
trap 'echo "Installation stopped at line $LINENO; earlier steps may have succeeded. Check: cryguard status. Full stop: sudo cryguard stop" >&2' ERR

sudo -v
sudo pacman -S --needed --noconfirm base-devel git python nftables iproute2 gtk4 python-gobject polkit polkit-gnome libappindicator
git clone --depth 1 --branch main --single-branch https://github.com/DarolCup/CryGUARD.git "$cryguard_install_dir/repo"
cd "$cryguard_install_dir/repo/linux"
makepkg --syncdeps --install --noconfirm

if [[ -n ${NIRI_SOCKET:-} || ${XDG_CURRENT_DESKTOP:-} == *niri* ]]; then
    /usr/bin/cryguard setup-niri
fi

if [[ ${1:-} == --no-start ]]; then
    echo 'Installed, not started. Use: sudo cryguard start; cryguard tray'
    exit 0
fi
sudo /usr/bin/cryguard start
systemctl --user daemon-reload
if [[ -n ${WAYLAND_DISPLAY:-}${DISPLAY:-} && -n ${DBUS_SESSION_BUS_ADDRESS:-} ]]; then
    # Reset a previous full-stop preference only after successful installation.
    /usr/bin/python3 -I -c 'import sys; sys.path.insert(0,"/usr/lib/cryguard"); from cryguard_linux.session import set_autostart; set_autostart(True)'
    cryguard_session_vars=()
    for name in WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP; do
        [[ -v $name ]] && cryguard_session_vars+=("$name")
    done
    if (( ${#cryguard_session_vars[@]} )); then
        systemctl --user import-environment "${cryguard_session_vars[@]}"
    fi
    systemctl --user enable cryguard-tray.service
    # An already running Python tray retains its old code after a package update.
    systemctl --user restart cryguard-tray.service
else
    echo 'No desktop session detected. The daemon is running; tray will start at graphical login.'
    systemctl --user enable cryguard-tray.service
fi
/usr/bin/cryguard doctor
echo 'CryGuard installed and protection enabled. Tray: right-click the shield. Full stop: sudo cryguard stop'
