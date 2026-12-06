#!/usr/bin/env python3
"""Repository Docker Compose dispatcher compatible with hardware-product-os."""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = ROOT / "compose.yaml"

SERVICES: dict[str, dict[str, object]] = {
    "eda": {"profile": "hardware", "shell_entry": True},
    "cad": {"profile": "hardware", "shell_entry": True},
    "fw": {"profile": "firmware", "shell_entry": True},
    "lint": {"profile": "lint", "shell_entry": True},
}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run SafeBridge VCI workflows inside pinned Docker containers.")
    parser.add_argument("--list", action="store_true", help="List available services")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON for --list")
    parser.add_argument("--build", action="store_true", help="Build image before running")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved docker compose command")
    parser.add_argument("service", nargs="?", help="Service name: eda | cad | fw | lint")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="Command to execute inside container")
    args = parser.parse_args(argv)

    if args.list or not args.service:
        if args.as_json:
            print(json.dumps({"compose_file": COMPOSE_FILE.name, "services": SERVICES}, indent=2))
        else:
            print(f"Compose file: {COMPOSE_FILE.name}")
            for name, cfg in SERVICES.items():
                print(f"  {name:10s} profile={cfg['profile']}")
        return 0

    if args.service not in SERVICES:
        print(f"Unknown service '{args.service}'. Available: {', '.join(sorted(SERVICES))}", file=sys.stderr)
        return 2

    cfg = SERVICES[args.service]
    base = ["docker", "compose", "-f", COMPOSE_FILE.name, "--profile", str(cfg["profile"])]

    if args.build:
        build_cmd = base + ["build", args.service]
        if args.dry_run:
            print(" ".join(shlex.quote(c) for c in build_cmd))
        else:
            rc = subprocess.run(build_cmd, cwd=str(ROOT), check=False).returncode
            if rc != 0:
                return rc

    cmd_args = args.command[1:] if args.command and args.command[0] == "--" else args.command
    run_cmd = base + ["run", "--rm", "-T", args.service]
    if cmd_args:
        joined = cmd_args[0] if len(cmd_args) == 1 else " ".join(shlex.quote(a) for a in cmd_args)
        run_cmd.append(joined)

    if args.dry_run:
        print(" ".join(shlex.quote(c) for c in run_cmd))
        return 0

    return subprocess.run(run_cmd, cwd=str(ROOT), check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
