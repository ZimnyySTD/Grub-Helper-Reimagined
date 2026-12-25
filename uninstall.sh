#!/usr/bin/env bash
set -euo pipefail

MODE="auto"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --user) MODE="user"; shift ;;
    --system) MODE="system"; shift ;;
    -h|--help)
      echo "Usage: ./uninstall.sh [--user | --system]"
      exit 0
      ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

if [[ "$MODE" == "auto" ]]; then
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    MODE="system"
  else
    MODE="user"
  fi
fi

if [[ "$MODE" == "system" ]]; then
  APP_DIR="/opt/grub-helper"
  BIN_PATH="/usr/local/bin/grub-helper"
  DESKTOP_PATH="/usr/share/applications/grub-helper.desktop"
  ICON_PATH="/usr/share/icons/hicolor/scalable/apps/grub-helper.svg"
else
  APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/grub-helper/app"
  BIN_PATH="$HOME/.local/bin/grub-helper"
  DESKTOP_PATH="${XDG_DATA_HOME:-$HOME/.local/share}/applications/grub-helper.desktop"
  ICON_PATH="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/grub-helper.svg"
fi

echo "==> Removing Grub Helper Reimagined ($MODE mode)..."
rm -rf "$APP_DIR"
rm -f "$BIN_PATH" "$DESKTOP_PATH" "$ICON_PATH"

echo "Grub Helper Reimagined uninstalled. (User settings in ~/.config/grub-helper and backups in ~/.local/share/grub-helper/backups were preserved.)"
