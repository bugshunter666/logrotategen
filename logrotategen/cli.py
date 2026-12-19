"""Command line entry point for logrotategen."""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
from typing import List, Optional, Tuple

from . import __version__
from .config import ConfigError, LogSpec, default_name, install_commands

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_USAGE = 3


class Parser(argparse.ArgumentParser):
    """Usage errors exit 3, not argparse's default 2, so each code means one thing."""

    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{self.prog}: {message}", file=sys.stderr)
        raise SystemExit(EXIT_USAGE)


def find_logrotate() -> Optional[str]:
    found = shutil.which("logrotate")
    if found:
        return found
    for path in ("/usr/sbin/logrotate", "/usr/bin/logrotate", "/sbin/logrotate"):
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def validate_config(text: str, name: str) -> Tuple[str, str]:
    """Run logrotate -d on the generated config. Returns (state, output)."""
    binary = find_logrotate()
    if not binary:
        return ("unavailable", "logrotate is not installed on this machine")
    with tempfile.TemporaryDirectory(prefix="logrotategen-") as tmp:
        conf = os.path.join(tmp, name)
        state = os.path.join(tmp, "state")
        with open(conf, "w", encoding="utf-8") as fh:
            fh.write(text)
        try:
            proc = subprocess.run(
                [binary, "-d", "-s", state, conf],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return ("unavailable", f"logrotate could not run: {exc}")
    output = (proc.stdout or "").strip()
    return ("passed" if proc.returncode == 0 else "failed", output)


def render(spec: LogSpec, state: str, detail: str, text: str, target: str) -> str:
    out = [f"logrotategen {__version__}"]
    out.append(f"  {spec.name}  {spec.summary()}")
    out.append("")
    if state == "failed":
        out.append("VALIDATION FAILED, nothing printed")
        out.append("  logrotate -d rejected this config:")
        for line in detail.splitlines()[-12:]:
            out.append(f"    {line}")
        return "\n".join(out)
    if state == "unavailable":
        out.append("NOT VALIDATED")
        out.append(f"  {detail}.")
        out.append("  Nothing has checked the syntax of this config. Run logrotate -d on it yourself,")
        out.append("  on a machine that has logrotate, before you deploy it.")
    else:
        out.append("VALIDATED")
        out.append("  logrotate -d accepted the config without errors.")
    out.append("")
    out.append(f"=== /etc/logrotate.d/{spec.name} ===")
    out.append(text.rstrip())
    out.append("")
    out.append("INSTALL")
    for i, command in enumerate(install_commands(spec.name, target), start=1):
        out.append(f"  {i}. {command}")
    return "\n".join(out)


def main(argv: Optional[List[str]] = None) -> int:
    p = Parser(
        prog="logrotategen",
        description="Write a logrotate config for your logs, check it with logrotate -d, then print it.",
        epilog="Examples:\n"
               "  logrotategen --path '/var/log/app/*.log' --daily --rotate 14 --compress\n"
               "  logrotategen --path /var/log/app.log --size 100M --postrotate 'systemctl reload app'\n"
               "  logrotategen --path /var/log/app.log --weekly --create '0640 www-data adm' --missingok",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--path", action="append", default=[], metavar="PATH",
                   help="log file or glob to rotate (repeatable)")
    p.add_argument("--name", default=None, help="config name (default: from the first path)")
    p.add_argument("--hourly", action="store_true", help="rotate hourly")
    p.add_argument("--daily", action="store_true", help="rotate daily")
    p.add_argument("--weekly", action="store_true", help="rotate weekly")
    p.add_argument("--monthly", action="store_true", help="rotate monthly")
    p.add_argument("--size", default=None, metavar="SIZE", help="rotate when larger than this, e.g. 100M")
    p.add_argument("--rotate", type=int, default=7, metavar="N", help="how many old files to keep (default 7)")
    p.add_argument("--compress", action="store_true", help="compress rotated files")
    p.add_argument("--delaycompress", action="store_true", help="compress one cycle later")
    p.add_argument("--missingok", action="store_true", help="do not complain when the log is absent")
    p.add_argument("--notifempty", dest="notifempty", action="store_true", default=True,
                   help="skip rotation when the log is empty (default)")
    p.add_argument("--rotate-empty", dest="notifempty", action="store_false",
                   help="rotate even when the log is empty")
    p.add_argument("--create", default=None, metavar="MODE [USER GROUP]",
                   help="create a new log file with these permissions")
    p.add_argument("--copytruncate", action="store_true",
                   help="copy then truncate, for programs that cannot reopen their log")
    p.add_argument("--postrotate", default=None, metavar="CMD",
                   help="command to run after rotation, e.g. 'systemctl reload app'")
    p.add_argument("--out", default=None, metavar="DIR", help="write the config here after validation")
    p.add_argument("--json", action="store_true", help="machine readable output")
    p.add_argument("--version", action="version", version=f"logrotategen {__version__}")
    args = p.parse_args(argv)

    frequency = None
    chosen = [name for name, flag in
              (("hourly", args.hourly), ("daily", args.daily), ("weekly", args.weekly),
               ("monthly", args.monthly)) if flag]
    if len(chosen) > 1:
        print(f"logrotategen: give one frequency, not {', '.join(chosen)}", file=sys.stderr)
        return EXIT_USAGE
    if chosen:
        frequency = chosen[0]

    if not args.path:
        print("logrotategen: no log path. Use --path '/var/log/app/*.log'", file=sys.stderr)
        return EXIT_USAGE

    if not args.missingok:
        for path in args.path:
            if not glob.glob(path):
                print(f"logrotategen: {path} matches nothing on this machine. Fix the path, "
                      "or add --missingok if the log appears later.", file=sys.stderr)
                return EXIT_USAGE

    name = args.name or default_name(args.path)
    try:
        spec = LogSpec(
            name=name,
            paths=args.path,
            frequency=frequency,
            size=args.size,
            rotate=args.rotate,
            compress=args.compress,
            delaycompress=args.delaycompress,
            missingok=args.missingok,
            notifempty=args.notifempty,
            create=args.create,
            postrotate=args.postrotate,
            copytruncate=args.copytruncate,
        )
        text = spec.render()
    except ConfigError as exc:
        print(f"logrotategen: {exc}", file=sys.stderr)
        return EXIT_USAGE

    state, detail = validate_config(text, spec.name)
    files: List[str] = []
    if args.out and state != "failed":
        os.makedirs(args.out, exist_ok=True)
        path = os.path.join(args.out, spec.name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        files.append(path)

    if args.json:
        print(json.dumps({
            "tool": "logrotategen",
            "version": __version__,
            "name": spec.name,
            "summary": spec.summary(),
            "validation": state,
            "validation_detail": detail,
            "config": text,
            "install": install_commands(spec.name),
            "files": files,
        }, indent=2, ensure_ascii=False))
    else:
        print(render(spec, state, detail, text, "/etc/logrotate.d"))

    return EXIT_INVALID if state == "failed" else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
