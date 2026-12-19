"""Build a logrotate configuration file from explicit choices."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional

FREQUENCIES = ("hourly", "daily", "weekly", "monthly", "yearly")


class ConfigError(ValueError):
    """The requested configuration cannot be expressed or is incomplete."""


@dataclass
class LogSpec:
    name: str
    paths: List[str]
    frequency: Optional[str] = None
    size: Optional[str] = None
    rotate: int = 7
    compress: bool = False
    delaycompress: bool = False
    missingok: bool = False
    notifempty: bool = True
    create: Optional[str] = None          # "0640 www-data adm"
    postrotate: Optional[str] = None
    copytruncate: bool = False

    def validate(self) -> None:
        if not self.name:
            raise ConfigError("a name is required: it becomes the file name in /etc/logrotate.d")
        if not all(c.isalnum() or c in "-_." for c in self.name):
            raise ConfigError("the name may only contain letters, digits, dash, underscore and dot")
        if not self.paths:
            raise ConfigError("at least one log path is required (--path)")
        for path in self.paths:
            if not path.startswith("/"):
                raise ConfigError(f"log path must be absolute: {path!r}")
            if path.endswith("/"):
                raise ConfigError(f"point at a file or a glob, not a directory: {path!r}")
        if not self.frequency and not self.size:
            raise ConfigError(
                "give a rotation trigger: one of --hourly, --daily, --weekly, --monthly, "
                "or --size (for example --size 100M)"
            )
        if self.frequency and self.frequency not in FREQUENCIES:
            raise ConfigError(f"unknown frequency {self.frequency!r}")
        if self.size and not self._valid_size(self.size):
            raise ConfigError(f"size must look like 100M, 50k or 1G, got {self.size!r}")
        if self.rotate < 1:
            raise ConfigError("--rotate must be at least 1, or old logs are deleted immediately")
        if self.delaycompress and not self.compress:
            raise ConfigError("--delaycompress only makes sense with --compress")
        if self.create:
            parts = self.create.split()
            if len(parts) not in (1, 3):
                raise ConfigError('--create takes "MODE" or "MODE USER GROUP", for example "0640 www-data adm"')
            if len(parts) == 1 and not parts[0].isdigit():
                raise ConfigError('--create MODE must be digits, for example 0640')
        if self.postrotate and "\n" in self.postrotate:
            raise ConfigError("--postrotate must be a single line")

    @staticmethod
    def _valid_size(size: str) -> bool:
        if not size:
            return False
        unit = size[-1].lower()
        number = size[:-1] if unit in "kmg" else size
        return number.isdigit() and int(number) > 0

    def render(self) -> str:
        self.validate()
        lines = [" ".join(self.paths) + " {"]
        if self.frequency:
            lines.append(f"    {self.frequency}")
        if self.size:
            lines.append(f"    size {self.size}")
        lines.append(f"    rotate {self.rotate}")
        if self.compress:
            lines.append("    compress")
        if self.delaycompress:
            lines.append("    delaycompress")
        if self.missingok:
            lines.append("    missingok")
        if self.notifempty:
            lines.append("    notifempty")
        if self.copytruncate:
            lines.append("    copytruncate")
        if self.create:
            lines.append(f"    create {self.create}")
        if self.postrotate:
            lines.append("    sharedscripts")
            lines.append("    postrotate")
            lines.append(f"        {self.postrotate}")
            lines.append("    endscript")
        lines.append("}")
        return "\n".join(lines) + "\n"

    def summary(self) -> str:
        trigger = self.frequency or f"size {self.size}"
        if self.frequency and self.size:
            trigger += f" or size {self.size}"
        bits = [trigger, f"keep {self.rotate}", "compress on" if self.compress else "compress off"]
        if self.notifempty:
            bits.append("skip empty")
        return ", ".join(bits)


def default_name(paths: List[str]) -> str:
    if not paths:
        return ""
    path = paths[0].rstrip("/")
    base = os.path.basename(path)
    if any(ch in base for ch in "*?["):
        # A glob such as /var/log/app/*.log names the directory, not the file.
        base = os.path.basename(os.path.dirname(path))
    if not base:
        base = "logs"
    stem = base.split(".")[0]
    return stem or "logs"


def install_commands(name: str, target_dir: str = "/etc/logrotate.d") -> List[str]:
    return [
        f"sudo cp {name} {target_dir}/{name}",
        f"sudo logrotate -d {target_dir}/{name}   # dry run, prints what would happen",
        f"sudo logrotate -f {target_dir}/{name}   # rotate once now, to prove it works",
    ]
