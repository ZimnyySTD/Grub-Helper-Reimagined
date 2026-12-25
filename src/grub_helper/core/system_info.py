"""Universal Linux OS, firmware, BLS, and GRUB2 environment detection."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from grub_helper.app_settings import AppSettings


@dataclass
class SystemInfo:
    """Snapshot of the host OS, firmware, and GRUB2 installation."""

    os_name: str = "Unknown Linux"
    os_id: str = "linux"
    os_id_like: str = ""
    distro_family: str = "linux"
    kernel: str = ""
    arch: str = ""
    boot_mode: str = "Unknown"  # "UEFI" or "Legacy BIOS"
    grub_version: str = "Not detected"
    grub_flavor: str = "grub"  # "grub" (Debian/Arch) or "grub2" (Fedora/RHEL/openSUSE)
    grub_dir: Path | None = None
    grub_cfg_path: Path | None = None
    default_grub_path: Path = field(default_factory=lambda: Path("/etc/default/grub"))
    themes_dir: Path | None = None
    custom_40_path: Path = field(default_factory=lambda: Path("/etc/grub.d/40_custom"))
    opensuse_custom_cfg: Path | None = None
    uses_bls: bool = False
    bls_entries_dir: Path | None = None
    mkconfig_cmd: list[str] = field(default_factory=list)
    grub_reboot_cmd: str | None = None
    grub_set_default_cmd: str | None = None
    grub_mkfont_cmd: str | None = None
    grubby_cmd: str | None = None
    has_os_prober: bool = False
    has_pkexec: bool = False
    has_systemd_boot: bool = False
    is_root: bool = False
    warnings: list[str] = field(default_factory=list)

    @property
    def mkconfig_display(self) -> str:
        return " ".join(self.mkconfig_cmd) if self.mkconfig_cmd else "Not found"


def _find_binary(names: list[str]) -> str | None:
    """Find a binary in PATH or standard sbin directories."""
    extra_dirs = ["/usr/sbin", "/sbin", "/usr/local/sbin", "/usr/bin", "/bin"]
    search_path = os.environ.get("PATH", "")
    combined_path = os.pathsep.join([search_path, *extra_dirs])
    for name in names:
        found = shutil.which(name, path=combined_path)
        if found:
            return found
    return None


def parse_os_release(content: str) -> dict[str, str]:
    """Parse /etc/os-release key=value pairs."""
    result: dict[str, str] = {}
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        val = val.strip().strip('"').strip("'")
        result[key.strip()] = val
    return result


def classify_distro_family(os_id: str, os_id_like: str) -> str:
    """Map os-release ID / ID_LIKE into a broad Linux family."""
    tokens = f"{os_id} {os_id_like}".lower().split()
    if any(t in tokens for t in ("arch", "manjaro", "endeavouros", "cachyos", "garuda")):
        return "arch"
    if any(t in tokens for t in ("debian", "ubuntu", "linuxmint", "pop", "elementary", "kali", "zorin")):
        return "debian"
    if any(t in tokens for t in ("fedora", "rhel", "centos", "rocky", "almalinux", "nobara")):
        return "fedora"
    if any(t in tokens for t in ("opensuse", "suse", "sles", "opensuse-tumbleweed", "opensuse-leap")):
        return "suse"
    if "gentoo" in tokens:
        return "gentoo"
    if "void" in tokens:
        return "void"
    return os_id or "linux"


def list_block_devices() -> list[dict[str, str]]:
    """Query lsblk for partitions with UUIDs so users can pick roots easily."""
    lsblk = _find_binary(["lsblk"])
    if not lsblk:
        return []
    try:
        proc = subprocess.run(
            [lsblk, "-J", "-o", "NAME,UUID,FSTYPE,LABEL,MOUNTPOINT,SIZE"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        if proc.returncode != 0:
            return []
        data = json.loads(proc.stdout)
    except Exception:
        return []

    devices: list[dict[str, str]] = []

    def _walk(nodes: list[dict]) -> None:
        for node in nodes:
            uuid = node.get("uuid") or ""
            if uuid:
                devices.append(
                    {
                        "name": str(node.get("name") or ""),
                        "uuid": str(uuid),
                        "fstype": str(node.get("fstype") or ""),
                        "label": str(node.get("label") or ""),
                        "mountpoint": str(node.get("mountpoint") or ""),
                        "size": str(node.get("size") or ""),
                    }
                )
            if "children" in node and isinstance(node["children"], list):
                _walk(node["children"])

    _walk(data.get("blockdevices", []))
    return devices


def detect_system_info(settings: "AppSettings | None" = None) -> SystemInfo:
    """Probe the current Linux system, BLS status, and GRUB2 installation."""
    info = SystemInfo()
    info.kernel = platform.release()
    info.arch = platform.machine()
    info.is_root = os.geteuid() == 0
    info.has_pkexec = _find_binary(["pkexec"]) is not None
    info.has_os_prober = _find_binary(["os-prober"]) is not None
    info.grubby_cmd = _find_binary(["grubby"])

    # 1. OS Release
    os_release_path = Path("/etc/os-release")
    if os_release_path.exists():
        try:
            parsed = parse_os_release(os_release_path.read_text(encoding="utf-8", errors="replace"))
            info.os_name = parsed.get("PRETTY_NAME") or parsed.get("NAME") or info.os_name
            info.os_id = parsed.get("ID", "linux").lower()
            info.os_id_like = parsed.get("ID_LIKE", "").lower()
            info.distro_family = classify_distro_family(info.os_id, info.os_id_like)
        except OSError:
            pass

    # 2. UEFI vs BIOS
    info.boot_mode = "UEFI" if Path("/sys/firmware/efi").exists() else "Legacy BIOS"

    # 3. Default GRUB file
    if settings and settings.custom_default_grub_path.strip():
        info.default_grub_path = Path(settings.custom_default_grub_path.strip()).expanduser()
    else:
        info.default_grub_path = Path("/etc/default/grub")

    if not info.default_grub_path.exists():
        info.warnings.append(f"{info.default_grub_path} was not found.")

    # 4. GRUB binary & version
    grub_bin = _find_binary(["grub-install", "grub2-install", "grub-mkconfig", "grub2-mkconfig"])
    if grub_bin:
        if "grub2" in Path(grub_bin).name:
            info.grub_flavor = "grub2"
        try:
            proc = subprocess.run([grub_bin, "--version"], capture_output=True, text=True, timeout=3)
            if proc.returncode == 0 and proc.stdout.strip():
                info.grub_version = proc.stdout.strip().splitlines()[0]
        except Exception:
            pass
    else:
        info.warnings.append("No GRUB binaries (grub-install / grub2-install) found in PATH.")

    # 5. GRUB directory & grub.cfg
    if settings and settings.custom_grub_dir.strip():
        info.grub_dir = Path(settings.custom_grub_dir.strip()).expanduser()
    else:
        for candidate in [Path("/boot/grub"), Path("/boot/grub2"), Path("/efi/grub")]:
            if candidate.exists():
                info.grub_dir = candidate
                break

    cfg_candidates: list[Path] = []
    if info.grub_dir:
        cfg_candidates.append(info.grub_dir / "grub.cfg")
    cfg_candidates.extend([
        Path("/boot/grub/grub.cfg"),
        Path("/boot/grub2/grub.cfg"),
        Path(f"/boot/efi/EFI/{info.os_id}/grub.cfg"),
        Path("/boot/efi/EFI/fedora/grub.cfg"),
        Path("/boot/efi/EFI/centos/grub.cfg"),
        Path("/boot/efi/EFI/rocky/grub.cfg"),
        Path("/boot/efi/EFI/almalinux/grub.cfg"),
        Path("/boot/efi/EFI/ubuntu/grub.cfg"),
        Path("/boot/efi/EFI/debian/grub.cfg"),
        Path("/boot/efi/EFI/opensuse/grub.cfg"),
        Path("/boot/efi/EFI/BOOT/grub.cfg"),
    ])
    for cfg in cfg_candidates:
        if cfg.exists():
            info.grub_cfg_path = cfg
            if info.grub_dir is None:
                info.grub_dir = cfg.parent
            break

    # Check for systemd-boot if no grub.cfg found
    if Path("/boot/loader/loader.conf").exists() or Path("/efi/loader/loader.conf").exists():
        info.has_systemd_boot = True
        if info.grub_cfg_path is None:
            info.warnings.append("systemd-boot detected instead of GRUB2. Some GRUB features may not apply.")
    elif info.grub_cfg_path is None:
        info.warnings.append("Could not locate grub.cfg (may require root or custom path in Settings).")

    # 6. BLS (Boot Loader Specification - Fedora/RHEL)
    bls_dir = Path("/boot/loader/entries")
    if bls_dir.is_dir():
        info.bls_entries_dir = bls_dir
        if info.distro_family == "fedora" or info.grubby_cmd is not None:
            info.uses_bls = True

    # Also check GRUB_ENABLE_BLSCORE in /etc/default/grub
    if info.default_grub_path.exists():
        try:
            dg_text = info.default_grub_path.read_text(encoding="utf-8", errors="replace")
            if "GRUB_ENABLE_BLSCORE=true" in dg_text or 'GRUB_ENABLE_BLSCORE="true"' in dg_text:
                info.uses_bls = True
        except OSError:
            pass

    # 7. openSUSE custom.cfg
    suse_custom = Path("/boot/grub2/custom.cfg")
    if suse_custom.exists() or info.distro_family == "suse":
        info.opensuse_custom_cfg = suse_custom

    # 8. Themes directory
    if settings and settings.custom_themes_dir.strip():
        info.themes_dir = Path(settings.custom_themes_dir.strip()).expanduser()
    else:
        theme_candidates: list[Path] = []
        if info.grub_dir:
            theme_candidates.append(info.grub_dir / "themes")
        theme_candidates.extend([
            Path("/boot/grub/themes"),
            Path("/boot/grub2/themes"),
            Path("/usr/share/grub/themes"),
            Path("/usr/share/grub2/themes"),
        ])
        for tdir in theme_candidates:
            if tdir.exists():
                info.themes_dir = tdir
                break
        if info.themes_dir is None and info.grub_dir:
            info.themes_dir = info.grub_dir / "themes"

    # 9. mkconfig command
    if settings and settings.custom_mkconfig_cmd.strip():
        info.mkconfig_cmd = settings.custom_mkconfig_cmd.strip().split()
    else:
        update_grub = _find_binary(["update-grub", "update-grub2"])
        if update_grub:
            info.mkconfig_cmd = [update_grub]
        else:
            mkcfg = _find_binary(["grub-mkconfig", "grub2-mkconfig"])
            if mkcfg:
                out_cfg = str(info.grub_cfg_path or (info.grub_dir / "grub.cfg" if info.grub_dir else "/boot/grub/grub.cfg"))
                info.mkconfig_cmd = [mkcfg, "-o", out_cfg]
            else:
                info.warnings.append("Neither update-grub nor grub-mkconfig was found.")

    # 10. Helper commands
    info.grub_reboot_cmd = _find_binary(["grub-reboot", "grub2-reboot"])
    info.grub_set_default_cmd = _find_binary(["grub-set-default", "grub2-set-default"])
    info.grub_mkfont_cmd = _find_binary(["grub-mkfont", "grub2-mkfont"])

    return info
