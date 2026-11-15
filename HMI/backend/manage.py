"""Maintenance commands for the HMI backend.

    python manage.py set-password            # change the admin password (prompted)
    python manage.py set-password --user ops # also change the username
    python manage.py check-config            # validate signals and page references
    python manage.py sync-signals --csv FILE # align signals with the PLC data-mapping CSV
    python manage.py normalize-csv --csv IN --out OUT  # write the cleaned-up mapping CSV
    python manage.py migrate-history         # rename history rows, fill Address on old rows
"""
from __future__ import annotations

import argparse
import getpass
import json
import sys

from werkzeug.security import generate_password_hash

import config_store
import signal_sync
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


RENAMES_FILE = "history_renames.json"


def renames_path():
    """Kept next to signals.json (or next to the legacy single config file)."""
    source = config_store._source()
    return (source if config_store._is_split(source) else source.parent) / RENAMES_FILE


def load_renames() -> list:
    path = renames_path()
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def sync_signals(csv_path: str, dry_run: bool) -> int:
    rows = signal_sync.read_csv(csv_path)
    config = config_store.load()
    report = signal_sync.sync(config, rows)
    resolve_signals(config.get("pages", {}), config["signals"])  # raises on a broken reference

    print(f"CSV labelled points: {len(rows)}")
    print(f"Signals relabelled:  {len(report['relabelled'])}")
    print(f"Signals added:       {len(report['added'])}")
    print(f"History renames:     {len(report['renames'])}")
    for line in report["settings"]:
        print(f"  settings  {line}")
    if report["numbered"]:
        print(f"Labels numbered because the CSV repeats them ({len(report['numbered'])}):")
        for signal_id in report["numbered"]:
            print(f"  {signal_id}: {config['signals'][signal_id]['label']}")
    if report["unlabelled"]:
        print("Signals whose address has no label in the CSV (kept, please check):")
        for signal_id in report["unlabelled"]:
            signal = config["signals"][signal_id]
            print(f"  {signal_id}: {signal['address']} {signal['label']}")
    if dry_run:
        print("Dry run: nothing written.")
        return 0

    config_store.save(config)
    renames = signal_sync.merge_renames(load_renames(), report["renames"])
    renames_path().write_text(json.dumps(renames, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Configuration saved. Run 'python manage.py migrate-history' to rename existing history rows.")
    return 0


def migrate_history(dry_run: bool) -> int:
    """Rename history channels after sync-signals and fill the Address column on old rows."""
    from data_collector.modbus_csv_db_collector import collection_config, parse_points

    config = config_store.snapshot()
    database = config_store.resolve_path(config["database_path"])
    table = config.get("data_collector", {}).get("output", {}).get("table_name", "database")
    if not database.exists():
        print(f"History database not found: {database}", file=sys.stderr)
        return 1
    print(f"Database: {database}  table: {table}")

    renames = load_renames()
    if renames:
        counts = signal_sync.migrate_history(database, table, renames, dry_run=dry_run)
        print(f"Rows with an old channel name: {counts['matched']}")
        if not dry_run:
            print(f"Renamed: {counts['renamed']}  duplicates removed: {counts['duplicates_removed']}")

    points = [(p.engine, p.channel_description, p.address) for p in parse_points(collection_config(config))]
    filled = signal_sync.backfill_addresses(database, table, points, dry_run=dry_run)
    print(f"Rows {'needing' if dry_run else 'given'} an Address: {filled}")
    if dry_run:
        print("Dry run: nothing changed.")
    return 0


def normalize_csv(source: str, target: str) -> int:
    text = signal_sync.normalized_csv_text(source)
    with open(target, "w", encoding="utf-8-sig", newline="") as handle:
        handle.write(text)
    print(f"Written {target}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    password = commands.add_parser("set-password", help="change the admin password")
    password.add_argument("--user", help="new admin username")
    commands.add_parser("check-config", help="validate the configuration")
    sync = commands.add_parser("sync-signals", help="align signals with the PLC data-mapping CSV")
    sync.add_argument("--csv", required=True, help="data-mapping CSV (data_type,address,label,...)")
    sync.add_argument("--dry-run", action="store_true", help="show the changes without saving")
    migrate = commands.add_parser("migrate-history", help="rename history rows and fill the Address column")
    migrate.add_argument("--dry-run", action="store_true", help="count the rows without changing them")
    normalize = commands.add_parser("normalize-csv", help="write the mapping CSV with cleaned-up labels")
    normalize.add_argument("--csv", required=True, help="original data-mapping CSV")
    normalize.add_argument("--out", required=True, help="file to write")
    args = parser.parse_args()
    if args.command == "set-password":
        return set_password(args.user)
    if args.command == "sync-signals":
        return sync_signals(args.csv, args.dry_run)
    if args.command == "normalize-csv":
        return normalize_csv(args.csv, args.out)
    if args.command == "migrate-history":
        return migrate_history(args.dry_run)
    return check_config()


if __name__ == "__main__":
    sys.exit(main())
