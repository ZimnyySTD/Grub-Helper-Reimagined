#!/usr/bin/env bash
set -euo pipefail

# Grub Helper — Universal Linux Installer
# Supports Arch, Debian/Ubuntu/Mint, Fedora/RHEL, openSUSE, Void, Alpine, Gentoo, etc.

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
MODE="auto"
SKIP_DEPS=0

usage() {
  cat <<EOF
Usage: ./install.sh [OPTIONS]

Options:
  --user       Install for the current user (~/.local/share/grub-helper, ~/.local/bin)
  --system     Install system-wide (/opt/grub-helper, /usr/local/bin) [requires root]
  --no-deps    Skip checking/installing distro system dependencies
  -h, --help   Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --user) MODE="user"; shift ;;
    --system) MODE="system"; shift ;;
    --no-deps) SKIP_DEPS=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1"; usage; exit 1 ;;
  esac
done

if [[ "$MODE" == "auto" ]]; then
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    MODE="system"
  else
    MODE="user"
  fi
fi

if [[ "$MODE" == "system" && "${EUID:-$(id -u)}" -ne 0 ]]; then
  echo "Error: --system installation requires root (run with sudo)." >&2
  exit 1
fi

if [[ "$MODE" == "system" ]]; then
  APP_DIR="/opt/grub-helper"
  BIN_DIR="/usr/local/bin"
  APPS_DIR="/usr/share/applications"
  ICON_DIR="/usr/share/icons/hicolor/scalable/apps"
else
  APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/grub-helper/app"
  BIN_DIR="$HOME/.local/bin"
  APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"
fi

detect_distro() {
  if [[ -f /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    echo "${ID:-linux} ${ID_LIKE:-}"
  else
    echo "linux"
  fi
}

install_system_deps() {
  local distro_info
  distro_info="$(detect_distro | tr '[:upper:]' '[:lower:]')"
  local need_python_venv=0
  local need_pkexec=0

  command -v python3 >/dev/null 2>&1 || need_python_venv=1
  python3 -m venv --help >/dev/null 2>&1 || need_python_venv=1
  command -v pkexec >/dev/null 2>&1 || need_pkexec=1

  if [[ "$need_python_venv" -eq 0 && "$need_pkexec" -eq 0 ]]; then
    return 0
  fi

  echo "==> Checking system prerequisites..."
  local run_as_root=""
  if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    if command -v sudo >/dev/null 2>&1; then
      run_as_root="sudo"
    else
      echo "Warning: Missing python3-venv or polkit (pkexec) and sudo is unavailable."
      echo "Please install python3, python3-venv, and polkit manually, then re-run."
      return 1
    fi
  fi

  if [[ "$distro_info" =~ (arch|manjaro|endeavouros|cachyos|garuda) ]]; then
    $run_as_root pacman -Sy --needed --noconfirm python polkit
  elif [[ "$distro_info" =~ (debian|ubuntu|linuxmint|pop|zorin|elementary|kali) ]]; then
    $run_as_root apt-get update
    $run_as_root apt-get install -y python3 python3-venv python3-pip policykit-1 libxcb-cursor0 libegl1 libxkbcommon-x11-0 || \
    $run_as_root apt-get install -y python3 python3-venv python3-pip pkexec libxcb-cursor0 libegl1 libxkbcommon-x11-0
  elif [[ "$distro_info" =~ (fedora|rhel|centos|rocky|almalinux|nobara) ]]; then
    $run_as_root dnf install -y python3 python3-pip polkit libxkbcommon-x11
  elif [[ "$distro_info" =~ (opensuse|suse|sles) ]]; then
    $run_as_root zypper --non-interactive install python3 python3-pip polkit
  elif [[ "$distro_info" =~ void ]]; then
    $run_as_root xbps-install -Sy python3 polkit
  elif [[ "$distro_info" =~ alpine ]]; then
    $run_as_root apk add --no-cache python3 py3-pip polkit
  else
    echo "Warning: Unrecognized distro ($distro_info). Ensure python3, venv, and pkexec are installed."
  fi
}

if [[ "$SKIP_DEPS" -eq 0 ]]; then
  install_system_deps
fi

echo "==> Installing Grub Helper Reimagined ($MODE mode) to $APP_DIR..."
mkdir -p "$APP_DIR" "$BIN_DIR" "$APPS_DIR" "$ICON_DIR"

# Copy source files into APP_DIR (excluding .venv, .git, caches)
rm -rf "$APP_DIR/src" "$APP_DIR/packaging"
cp -r "$SCRIPT_DIR/src" "$APP_DIR/src"
cp -r "$SCRIPT_DIR/packaging" "$APP_DIR/packaging"
cp "$SCRIPT_DIR/pyproject.toml" "$APP_DIR/pyproject.toml"
cp "$SCRIPT_DIR/README.md" "$APP_DIR/README.md"
[[ -f "$SCRIPT_DIR/LICENSE" ]] && cp "$SCRIPT_DIR/LICENSE" "$APP_DIR/LICENSE"

# Create or refresh isolated virtual environment
if [[ ! -d "$APP_DIR/venv" ]]; then
  python3 -m venv "$APP_DIR/venv"
fi

"$APP_DIR/venv/bin/python" -m pip install --upgrade pip setuptools wheel
"$APP_DIR/venv/bin/python" -m pip install --no-cache-dir "$APP_DIR"

# Link executable
ln -sf "$APP_DIR/venv/bin/grub-helper" "$BIN_DIR/grub-helper"

# Install desktop entry and icon
sed "s|^Exec=.*|Exec=$BIN_DIR/grub-helper|" \
  "$APP_DIR/packaging/grub-helper.desktop" > "$APPS_DIR/grub-helper.desktop"
chmod 644 "$APPS_DIR/grub-helper.desktop"

cp "$APP_DIR/packaging/grub-helper.svg" "$ICON_DIR/grub-helper.svg"
chmod 644 "$ICON_DIR/grub-helper.svg"

# Refresh desktop / icon caches if available
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$(dirname "$(dirname "$ICON_DIR")")" >/dev/null 2>&1 || true
fi

echo ""
echo "Grub Helper Reimagined installed successfully!"
echo "  Executable: $BIN_DIR/grub-helper"
echo "  Desktop file: $APPS_DIR/grub-helper.desktop"
if [[ "$MODE" == "user" && ":$PATH:" != *":$BIN_DIR:"* ]]; then
  echo "  Note: Add '$BIN_DIR' to your PATH to launch 'grub-helper' from any terminal."
fi
echo "You can now launch Grub Helper from your application menu or run: $BIN_DIR/grub-helper"
