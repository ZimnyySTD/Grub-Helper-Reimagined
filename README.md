# Grub Helper Reimagined

Universal Linux **GRUB2** configuration, theme, and boot entry manager built with Python & PySide6.

## Features
- **System & GRUB Dashboard**: Detects your Linux distro, kernel, architecture, UEFI/BIOS mode, GRUB version & flavor (`grub` / `grub2`), BLS status (Fedora/RHEL), `/etc/default/grub`, `grub.cfg`, themes directory, and `update-grub` / `grub-mkconfig` command.
- **Database-Style & Raw Config Editor**: Toggle `/etc/default/grub` options on/off (`#` comment state), filter by category or search text, add custom `KEY=VALUE` options, or switch to the built-in raw text editor with live bidirectional sync and unified diff confirmation.
- **Universal GRUB Theme Manager**: Install themes from `.zip`, `.tar.gz`, `.tgz`, `.tar.xz`, `.tar.bz2`, `.tar`, or folders (auto-discovers `theme.txt` and prompts if multiple variants exist), preview backgrounds, swap wallpapers, and edit `theme.txt`.
- **Boot Entries & Custom Entry Manager**:
  - Inspect, rename, edit kernel arguments, or remove entries in `grub.cfg`.
  - Set default or one-time next boot (`grub-set-default` / `grub-reboot`).
  - Edit **Fedora/RHEL BLS entries** (`/boot/loader/entries/*.conf`) and set default kernel via `grubby`.
  - Add, rename, or remove persistent custom entries in `/etc/grub.d/40_custom` (or `/boot/grub2/custom.cfg` on openSUSE) with a built-in Partition UUID picker.
- **Automatic Rice / Desktop Theme Matching**: Automatically matches **Caelestia Dots**, **Matugen**, **Pywal / Wallust**, **GTK 3/4**, and **KDE Plasma** color schemes live, or use built-in Dark / Light / System themes with custom accent colors.
- **Safety & Backups**: Automatic timestamped backups before applying changes, diff viewer, one-click rollback, and Dry-Run Mode.

## Installation (Universal Linux)

### 1. Clone and install (User-local — recommended, no root required)
```bash
git clone https://github.com/ZimnyySTD/Grub-Helper-Reimagined.git
cd Grub-Helper-Reimagined
./install.sh
```
This installs into `~/.local/share/grub-helper/app`, links `~/.local/bin/grub-helper`, and adds the desktop launcher and icon to `~/.local/share/applications`.

> **Note:** Make sure `~/.local/bin` is in your `PATH`, or launch **Grub Helper Reimagined** directly from your application menu.

### 2. System-wide install (All users)
```bash
git clone https://github.com/ZimnyySTD/Grub-Helper-Reimagined.git
cd Grub-Helper-Reimagined
sudo ./install.sh --system
```
This installs into `/opt/grub-helper`, links `/usr/local/bin/grub-helper`, and adds the desktop launcher and icon to `/usr/share/applications`.

### Installer Options
- `./install.sh --user`: Install for the current user only.
- `sudo ./install.sh --system`: Install system-wide for all users.
- `./install.sh --no-deps`: Skip automatic distro dependency checks (`python3-venv`, `polkit`, Qt6 runtime libs).

### Uninstalling
```bash
./uninstall.sh         # User-local install
sudo ./uninstall.sh --system   # System-wide install
```

## Supported Distributions
- **Arch Linux / Manjaro / EndeavourOS / CachyOS** (`grub-mkconfig`, `/boot/grub`)
- **Debian / Ubuntu / Linux Mint / Zorin / Kali** (`update-grub`, `/boot/grub`)
- **Fedora / RHEL / CentOS Stream / Rocky / AlmaLinux** (`grub2-mkconfig`, BLS `/boot/loader/entries/*.conf`, `grubby`)
- **openSUSE Tumbleweed / Leap** (`grub2-mkconfig`, `/boot/grub2/custom.cfg`)
- **Void Linux / Gentoo / Alpine** (and any custom layout via Settings path overrides)

## Development & Tests

```bash
git clone https://github.com/ZimnyySTD/Grub-Helper-Reimagined.git
cd Grub-Helper-Reimagined
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
```

## License
MIT — see [LICENSE](LICENSE).
