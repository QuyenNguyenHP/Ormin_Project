"""Collect every configured signal from Modbus into CSV files and SQLite history."""
from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import sys
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NamedTuple

from pymodbus.exceptions import ModbusException

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_collector import delivery, stability  # noqa: E402
import config_store  # noqa: E402
import modbus_core  # noqa: E402

DEFAULT_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
CSV_COLUMNS = ["Engine", "Address", "Channel Description", "Timestamp", "Value", "Unit"]


class HistoryRow(NamedTuple):
    """One reading, in CSV column order. Address is the visible Modbus address (40038, 10001)."""

    engine: int
    address: int
    channel_description: str
    timestamp: str
    value: float
    unit: str


@dataclass(frozen=True)
class PointConfig:
    engine: int
    channel_description: str
    source_type: str
    address: int
    unit: str
    scale: float = 1.0
    precision: int | None = None
    data_type: str = "uint16"
    register_count: int = 1
    enabled: bool = True


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Read Modbus points from a JSON configuration, write each snapshot to a new CSV, "
            "and upsert them into the SQLite database used by the backend."
        )
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=config_store.CONFIG_SOURCE,
        help=f"Config directory or legacy JSON file. Default: {config_store.CONFIG_SOURCE}",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Collect one snapshot only, then exit.",
    )
    return parser.parse_args()


def quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def ensure_parent_directory(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def resolve_path(base_dir: Path, raw_path: str) -> Path:
    candidate = Path(raw_path)
    return candidate if candidate.is_absolute() else (base_dir / candidate).resolve()


def parse_points(config: dict[str, Any]) -> list[PointConfig]:
    points: list[PointConfig] = []
    for index, item in enumerate(config.get("points", []), start=1):
        try:
            point = PointConfig(
                engine=int(item["engine"]),
                channel_description=str(item["channel_description"]).strip(),
                source_type=str(item["source_type"]).strip(),
                address=int(item["address"]),
                unit=str(item.get("unit", "")).strip(),
                scale=float(item.get("scale", 1)),
                precision=(
                    int(item["precision"])
                    if item.get("precision") is not None
                    else None
                ),
                data_type=str(item.get("data_type", "uint16")).strip().lower(),
                register_count=int(item.get("register_count", 1)),
                enabled=bool(item.get("enabled", True)),
            )
        except KeyError as exc:
            raise ValueError(f"Point #{index} is missing required field: {exc}") from exc

        if point.source_type not in {"holding_register", "discrete_input"}:
            raise ValueError(
                f"Point #{index} has unsupported source_type: {point.source_type}"
            )
        if not point.channel_description:
            raise ValueError(f"Point #{index} has empty channel_description")
        if not point.unit and point.source_type == "holding_register":
            raise ValueError(f"Point #{index} has empty unit")

        if point.enabled:
            points.append(point)

    if not points:
        raise ValueError("Config does not contain any enabled points.")

    return points


def read_snapshot(
    modbus_config: dict[str, Any],
    points: list[PointConfig],
) -> list[HistoryRow]:
    timestamp_format = str(modbus_config.get("timestamp_format", DEFAULT_TIMESTAMP_FORMAT))
    timestamp = datetime.now(timezone.utc).strftime(timestamp_format)
    unit_id = int(modbus_config.get("unit_id", 1))

    client = modbus_core.open_client(modbus_config)
    try:
        data = modbus_core.read_mappings(client, unit_id, points, strict=True)
    finally:
        client.close()

    return [
        HistoryRow(
            point.engine,
            point.address,
            point.channel_description,
            timestamp,
            float(modbus_core.scale_value(modbus_core.raw_value(point, data), point.scale, point.precision)),
            point.unit,
        )
        for point in points
    ]


def write_rows_to_new_csv(
    csv_directory: Path,
    rows: list[HistoryRow],
) -> Path:
    csv_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    csv_path = csv_directory / f"{delivery.FILENAME_PREFIX}_{timestamp}.csv"
    sequence = 1
    while csv_path.exists():
        csv_path = csv_directory / f"{delivery.FILENAME_PREFIX}_{timestamp}_{sequence:02d}.csv"
        sequence += 1
    temporary = csv_path.with_suffix(".part")
    with temporary.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(rows)
    return temporary.replace(csv_path)


def create_table(connection: sqlite3.Connection, table_name: str) -> None:
    quoted_table = quote_identifier(table_name)
    connection.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {quoted_table} (
            "Engine" INTEGER NOT NULL,
            "Address" INTEGER,
            "Channel Description" TEXT NOT NULL,
            "Timestamp" DATETIME NOT NULL,
            "Value" REAL NOT NULL,
            "Unit" TEXT NOT NULL,
            UNIQUE ("Engine", "Channel Description", "Timestamp")
        )
        """
    )
    columns = {row[1] for row in connection.execute(f"PRAGMA table_info({quoted_table})")}
    if "Address" not in columns:  # databases created before the Address column existed
        connection.execute(f'ALTER TABLE {quoted_table} ADD COLUMN "Address" INTEGER')
    connection.execute(
        f"""
        CREATE INDEX IF NOT EXISTS {quote_identifier(f'idx_{table_name}_engine_timestamp')}
        ON {quoted_table} ("Engine", "Timestamp")
        """
    )


def import_rows_to_database(
    database_path: Path,
    table_name: str,
    rows: list[HistoryRow],
    retention_days: int | None = config_store.DEFAULT_RETENTION_DAYS,
) -> tuple[int, int]:
    ensure_parent_directory(database_path)

    inserted_count = 0
    updated_count = 0
    quoted_table = quote_identifier(table_name)

    with closing(sqlite3.connect(database_path)) as connection:
        create_table(connection, table_name)
        cursor = connection.cursor()

        for row in rows:
            existing_row = connection.execute(
                f"""
                SELECT "Value", "Unit"
                FROM {quoted_table}
                WHERE "Engine" = ?
                  AND "Channel Description" = ?
                  AND "Timestamp" = ?
                """,
                (row.engine, row.channel_description, row.timestamp),
            ).fetchone()

            cursor.execute(
                f"""
                INSERT INTO {quoted_table} (
                    "Engine",
                    "Address",
                    "Channel Description",
                    "Timestamp",
                    "Value",
                    "Unit"
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT("Engine", "Channel Description", "Timestamp")
                DO UPDATE SET
                    "Address" = excluded."Address",
                    "Value" = excluded."Value",
                    "Unit" = excluded."Unit"
                """,
                tuple(row),
            )

            if existing_row is None:
                inserted_count += 1
                continue

            if float(existing_row[0]) != row.value or str(existing_row[1]) != row.unit:
                updated_count += 1

        if retention_days is not None and retention_days > 0:
            connection.execute(
                f'DELETE FROM {quoted_table} WHERE "Timestamp" < datetime(?, ?)',
                ("now", f"-{int(retention_days)} days"),
            )

        connection.commit()

    return inserted_count, updated_count


def print_snapshot_summary(
    rows: list[HistoryRow],
    inserted_count: int,
    updated_count: int,
    csv_path: Path,
    database_path: Path,
    table_name: str,
) -> None:
    print(f"Collected rows: {len(rows)}")
    if rows:
        print(f"Timestamp: {rows[0].timestamp}")
    print(f"CSV file: {csv_path}")
    print(f"Database: {database_path}")
    print(f"Table: {table_name}")
    print(f"Inserted rows: {inserted_count}")
    print(f"Updated rows: {updated_count}")


def collection_config(backend: dict[str, Any]) -> dict[str, Any]:
    """Collect every shared signal, including any legacy history aliases."""
    config = dict(backend["data_collector"])
    config["modbus"] = {**backend["modbus"], **config.get("modbus", {})}
    config["output"] = {**config["output"], "database_path": backend["database_path"]}
    points = []
    for signal_id, signal in backend["signals"].items():
        history = signal.get("history", {})
        if not history.get("enabled", True):
            continue
        match = re.search(r"(?:^|\.)engine_(\d+)(?:[._]|$)", signal_id)
        point = {
            **signal,
            "signal_id": signal_id,
            "engine": int(match[1]) if match else 0,
            "channel_description": signal.get("label") or signal_id,
            "unit": signal.get("unit", "state" if signal["source_type"] == "discrete_input" else "-"),
            **{key: value for key, value in history.items() if key != "aliases"},
        }
        points.append(point)
        for alias in history.get("aliases", []):
            points.append({**point, **alias})
    config["points"] = points
    return config


def run_collection(
    config_path: Path, once: bool
) -> None:
    config_path = config_path.resolve()
    if not config_path.exists():
        raise FileNotFoundError(f"Collector config not found: {config_path}")

    config = collection_config(config_store.load(config_path))
    base_dir = config_store.base_dir(config_path)
    points = parse_points(config)

    output_config = config["output"]
    csv_directory = base_dir / delivery.csv_storage(output_config)
    database_path = resolve_path(base_dir, str(config["output"]["database_path"]))
    table_name = str(config["output"].get("table_name", "database"))
    retention_days = config_store.retention_days(config["output"])
    poll_interval_seconds = max(0.1, float(config["modbus"].get("poll_interval_seconds", 5)))
    retry_interval_seconds = 60.0

    transfer = config.get("delivery", {})
    inbox = delivery.queue_root(csv_directory, transfer) / "inbox"
    retrying = False
    stability.record("collector", starts=1)
    while True:
        collection_started_at = time.monotonic()
        try:
            rows = read_snapshot(config["modbus"], points)
        except (ModbusException, OSError, RuntimeError) as exc:
            stability.record("collector", connected=False, read_failures=1)
            if once:
                raise
            print(
                f"Modbus collection failed: {exc}. Retrying in 60 seconds.",
                flush=True,
            )
            retrying = True
            time.sleep(retry_interval_seconds)
            continue
        if retrying:
            print("Modbus connection restored. Resuming collection.", flush=True)
            retrying = False
        try:
            inserted_count, updated_count = import_rows_to_database(
                database_path, table_name, rows, retention_days,
            )
            stability.record("collector", connected=True, snapshots=1,
                             inserted_rows=inserted_count, updated_rows=updated_count)
            destination = inbox if transfer.get("enabled") and rows else csv_directory
            csv_path = write_rows_to_new_csv(destination, rows)
            stability.record("collector", csv_files=1, file=csv_path)
        except (sqlite3.Error, OSError):
            stability.record("collector", connected=True, storage_failures=1)
            raise
        print_snapshot_summary(
            rows,
            inserted_count,
            updated_count,
            csv_path,
            database_path,
            table_name,
        )

        if once:
            return

        collection_duration = time.monotonic() - collection_started_at
        time.sleep(max(0.0, poll_interval_seconds - collection_duration))


def main() -> None:
    args = parse_args()
    run_collection(args.config, args.once)


if __name__ == "__main__":
    main()
