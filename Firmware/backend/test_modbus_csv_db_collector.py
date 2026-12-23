import unittest
import sqlite3
import tempfile
import csv
import json
from unittest.mock import patch
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pymodbus.exceptions import ModbusIOException

import config_store
from data_collector.modbus_csv_db_collector import (
    import_rows_to_database, parse_points, collection_config, HistoryRow, CSV_COLUMNS,
    run_collection,
)


class EngineStatusCollectorTests(unittest.TestCase):
    def test_modbus_timeout_retries_and_recovers(self):
        module = "data_collector.modbus_csv_db_collector"
        config = Path(__file__).resolve().parent / "config"
        rows = [HistoryRow(1, 40001, "Power", "2026-12-21 06:30:00", 1.0, "kW")]
        with patch(module + ".read_snapshot", side_effect=[ModbusIOException("timeout"), rows]) as read, \
             patch(module + ".time.sleep", side_effect=[None, StopIteration]) as sleep, \
             patch(module + ".import_rows_to_database", return_value=(1, 0)) as save, \
             patch(module + ".write_rows_to_new_csv") as csv_write, \
             patch(module + ".print_snapshot_summary"):
            with self.assertRaises(StopIteration):
                run_collection(config, once=False)
        self.assertEqual(sleep.call_args_list[0].args, (60.0,))
        self.assertEqual(read.call_count, 2)
        save.assert_called_once()
        csv_write.assert_called_once()
        self.assertEqual(csv_write.call_args.args[1], rows)

    def test_all_backend_signals_reach_csv_and_database(self):
        base = Path(__file__).resolve().parent
        backend = config_store.load(base / "config")
        collector = collection_config(backend)
        points = parse_points(collector)
        for signal_id, signal in backend["signals"].items():
            if not signal.get("history", {}).get("enabled", True):
                continue  # a second signal on an already recorded address
            if signal["source_type"] == "discrete_input":
                self.assertTrue(any(p.get("signal_id") == signal_id for p in collector["points"]))
            else:
                self.assertTrue(any(p.address == signal["address"] and p.source_type == "holding_register" for p in points))
        self.assertEqual(len({(p.engine, p.channel_description) for p in points}), len(points))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            collector["output"].update(csv_directory=str(root / "csv"), database_path=str(root / "history.db"))
            config_path = root / "collector.json"
            backend["data_collector"]["output"] = collector["output"]
            backend["database_path"] = str(root / "history.db")
            config_path.write_text(json.dumps(backend))

            def snapshot(modbus, selected):
                timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
                return [HistoryRow(p.engine, p.address, p.channel_description, timestamp, 1.0, p.unit) for p in selected]

            with patch("data_collector.modbus_csv_db_collector.read_snapshot", side_effect=snapshot):
                run_collection(config_path, once=True)
            with (next((root / "csv").glob("*.csv"))).open(encoding="utf-8-sig") as file:
                reader = csv.DictReader(file)
                csv_rows = list(reader)
            self.assertEqual(reader.fieldnames, CSV_COLUMNS)
            self.assertEqual(len(csv_rows), len(points))
            power = next(row for row in csv_rows if row["Engine"] == "1" and row["Channel Description"] == "Engine power")
            self.assertEqual(power["Address"], "40038")
            with closing(sqlite3.connect(root / "history.db")) as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM "database"').fetchone()[0], len(points))
                self.assertEqual(connection.execute(
                    'SELECT "Address" FROM "database" WHERE "Engine" = 1 AND "Channel Description" = ?', ("Engine power",)
                ).fetchone()[0], 40038)

    def test_signals_are_collected_without_a_separate_point_list(self):
        backend = {
            "database_path": "database/history", "modbus": {"host": "localhost"},
            "signals": {
                "engine_1.custom": {"label": "Custom", "unit": "C", "source_type": "holding_register", "address": 40004, "scale": 0.5,
                    "history": {"aliases": [{"engine": 0, "channel_description": "Legacy custom"}]}},
                "disabled": {"source_type": "discrete_input", "address": 10001, "history": {"enabled": False}},
                "devices.new": {"source_type": "discrete_input", "address": 11638},
            },
            "data_collector": {"output": {}},
        }
        points = parse_points(collection_config(backend))
        self.assertEqual(len(points), 3)
        self.assertEqual(points[0].engine, 1)
        self.assertEqual(points[0].address, 40004)
        self.assertEqual(points[0].scale, 0.5)
        self.assertEqual(points[1].channel_description, "Legacy custom")
        self.assertEqual(points[1].engine, 0)
        self.assertEqual(points[2].unit, "state")
        backend["signals"]["engine_1.custom"]["address"] = 40005
        self.assertEqual(parse_points(collection_config(backend))[1].address, 40005)
        backend["signals"]["engine_1.custom"]["history"]["enabled"] = False
        self.assertEqual(len(parse_points(collection_config(backend))), 1)

    def test_database_import_automatically_keeps_latest_90_days(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            database = Path(temporary_directory) / "history.sqlite3"
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            old = (now - timedelta(days=91)).isoformat(sep=" ", timespec="seconds")
            recent = (now - timedelta(days=75)).isoformat(sep=" ", timespec="seconds")
            rows = [
                HistoryRow(1, 10001, "Old status", old, 0.0, "state"),
                HistoryRow(1, 10002, "Recent status", recent, 1.0, "state"),
            ]

            import_rows_to_database(database, "database", rows)

            with closing(sqlite3.connect(database)) as connection:
                channels = [row[0] for row in connection.execute(
                    'SELECT "Channel Description" FROM "database"'
                )]
            self.assertEqual(channels, ["Recent status"])

    def test_existing_database_gets_the_address_column(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            database = Path(temporary_directory) / "history.sqlite3"
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute(
                    'CREATE TABLE "database" ("Engine" INTEGER NOT NULL, "Channel Description" TEXT NOT NULL, '
                    '"Timestamp" DATETIME NOT NULL, "Value" REAL NOT NULL, "Unit" TEXT NOT NULL, '
                    'UNIQUE ("Engine", "Channel Description", "Timestamp"))'
                )
                connection.execute('INSERT INTO "database" VALUES (1, "Engine power", "2026-01-01 00:00:00", 5, "kW")')
            now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            import_rows_to_database(database, "database", [HistoryRow(1, 40038, "Engine power", now, 6.0, "kW")], retention_days=None)
            with closing(sqlite3.connect(database)) as connection:
                stored = connection.execute(
                    'SELECT "Address", "Value" FROM "database" ORDER BY "Timestamp"'
                ).fetchall()
            self.assertEqual(stored, [(None, 5.0), (40038, 6.0)])


if __name__ == "__main__":
    unittest.main()
