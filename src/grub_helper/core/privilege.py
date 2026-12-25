"""Privilege elevation (pkexec) and safe command execution."""

from __future__ import annotations

import os
import shlex
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CommandResult:
    """Result of a privileged or unprivileged system command."""

    returncode: int
    stdout: str
    stderr: str
    command: list[str]
    dry_run: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def run_privileged_script(
    script_lines: list[str],
    dry_run: bool = False,
    timeout: int = 120,
) -> CommandResult:
    """Execute a multi-step shell script with pkexec (single password prompt)."""
    script_body = "#!/bin/bash\nset -e\n" + "\n".join(script_lines) + "\n"

    if dry_run:
        return CommandResult(
            returncode=0,
            stdout=f"[DRY RUN] Would execute as root:\n{script_body}",
            stderr="",
            command=["pkexec", "bash", "<script>"],
            dry_run=True,
        )

    is_root = os.geteuid() == 0
    with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False, encoding="utf-8") as tmp:
        tmp.write(script_body)
        tmp_path = tmp.name

    try:
        os.chmod(tmp_path, 0o700)
        cmd = ["bash", tmp_path] if is_root else ["pkexec", "bash", tmp_path]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return CommandResult(
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            command=cmd,
        )
    except subprocess.TimeoutExpired:
        return CommandResult(
            returncode=124,
            stdout="",
            stderr=f"Command timed out after {timeout}s.",
            command=["pkexec", "bash", tmp_path],
        )
    except FileNotFoundError as exc:
        return CommandResult(
            returncode=127,
            stdout="",
            stderr=str(exc),
            command=["pkexec"],
        )
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def write_file_and_mkconfig(
    target_path: Path,
    content: str,
    mkconfig_cmd: list[str],
    dry_run: bool = False,
    run_mkconfig: bool = True,
) -> CommandResult:
    """Atomically write a system config file and optionally regenerate grub.cfg."""
    with tempfile.NamedTemporaryFile("w", suffix=".grub", delete=False, encoding="utf-8") as stage:
        stage.write(content)
        stage_path = stage.name

    try:
        os.chmod(stage_path, 0o644)
        lines = [
            f"install -m 644 {shlex.quote(stage_path)} {shlex.quote(str(target_path))}",
        ]
        if run_mkconfig and mkconfig_cmd:
            lines.append(" ".join(shlex.quote(part) for part in mkconfig_cmd))
        return run_privileged_script(lines, dry_run=dry_run)
    finally:
        try:
            os.unlink(stage_path)
        except OSError:
            pass


def run_single_command(cmd: list[str], needs_root: bool = True, dry_run: bool = False) -> CommandResult:
    """Run a single command, elevating with pkexec if needed."""
    if dry_run:
        return CommandResult(
            returncode=0,
            stdout=f"[DRY RUN] Would run: {' '.join(shlex.quote(c) for c in cmd)}",
            stderr="",
            command=cmd,
            dry_run=True,
        )
    full_cmd = cmd if (not needs_root or os.geteuid() == 0) else ["pkexec", *cmd]
    try:
        proc = subprocess.run(full_cmd, capture_output=True, text=True, timeout=120)
        return CommandResult(
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            command=full_cmd,
        )
    except Exception as exc:
        return CommandResult(returncode=1, stdout="", stderr=str(exc), command=full_cmd)
