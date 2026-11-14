"""Maintenance commands for the HMI backend.

    python manage.py set-password            # change the admin password (prompted)
    python manage.py set-password --user ops # also change the username
    python manage.py check-config            # validate signals and page references
"""
from __future__ import annotations

import argparse
import getpass
import sys

from werkzeug.security import generate_password_hash

import config_store
from signal_config import mapping_nodes, reference_nodes, resolve_signals


def set_password(username: str | None) -> int:
    password = getpass.getpass("New admin password: ")
    if len(password) < 8:
        print("Password must be at least 8 characters.", file=sys.stderr)
        return 1
    if password != getpass.getpass("Repeat password: "):
        print("Passwords do not match.", file=sys.stderr)
        return 1

    def apply(config: dict) -> None:
        current = config.get("admin_credentials", {})
        config["admin_credentials"] = {
            "username": username or current.get("username", "admin"),
            "password_hash": generate_password_hash(password),
        }

    config = config_store.update(apply)
    print(f"Password updated for '{config['admin_credentials']['username']}'.")
    return 0


def check_config() -> int:
    config = config_store.snapshot()
    signals, pages = config.get("signals", {}), config.get("pages", {})
    resolved = resolve_signals(pages, signals)  # raises on unknown references
    used = {node["signal"] for _, node in reference_nodes(pages)}
    unused = sorted(set(signals) - used)
    print(f"Signals: {len(signals)}  page references: {len(list(reference_nodes(pages)))}  "
          f"live mappings: {len(list(mapping_nodes(resolved)))}")
    if unused:
        print(f"Signals not shown on any page ({len(unused)}): {', '.join(unused[:10])}{' ...' if len(unused) > 10 else ''}")
    print("Configuration OK.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    password = commands.add_parser("set-password", help="change the admin password")
    password.add_argument("--user", help="new admin username")
    commands.add_parser("check-config", help="validate the configuration")
    args = parser.parse_args()
    if args.command == "set-password":
        return set_password(args.user)
    return check_config()


if __name__ == "__main__":
    sys.exit(main())
