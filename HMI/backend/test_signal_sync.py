import json
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

import config_store
import signal_sync
from signal_config import resolve_signals


def rows(*items):
    return [{"source_type": source_type, "address": address, "label": label} for source_type, address, label in items]


class NormalizeLabelTest(unittest.TestCase):
    def test_sentence_case_keeps_plant_abbreviations(self):
        cases = {
            "D/G#1 Over Speed": "D/G#1 over speed",
            "D/G#1 L.O press.switch for engine(1st)": "D/G#1 LO pressure switch for engine (1st)",
            "D/G#1 Thermal switch for alternator beaing (Anti-Fly-wheel side)":
                "D/G#1 thermal switch for alternator bearing (anti-fly-wheel side)",
            "No.1 Turning Motor -Remote mode": "No.1 turning motor - remote mode",
            "No.2DO Feed Pump - Auto start": "No.2 DO feed pump - auto start",
            "PRESS SENSOR FOR AIR RECEIVER": "Pressure sensor for air receiver",
            "D/G#1 VCB Status: Fault (Non-close)/trip": "D/G#1 VCB status: fault (non-close)/trip",
            "(Thermostat switch for drain tank heater)": "Thermostat switch for drain tank heater",
            "Heat trace No.12": "Heat trace No.12",
            "D/G#1 DO Transfer Flow (H)": "D/G#1 DO transfer flow (H)",
            "D/G#2 HO Engine Return Flow  (L)": "D/G#2 HO engine return flow (L)",
        }
        for raw, expected in cases.items():
            self.assertEqual(signal_sync.normalize_label(raw), expected, raw)

    def test_engine_of_address(self):
        self.assertEqual(signal_sync.engine_of_address("discrete_input", 10001), 1)
        self.assertEqual(signal_sync.engine_of_address("discrete_input", 10401), 2)
        self.assertEqual(signal_sync.engine_of_address("discrete_input", 11601), 0)
        self.assertEqual(signal_sync.engine_of_address("holding_register", 40314), 4)
        self.assertEqual(signal_sync.engine_of_address("holding_register", 40401), 0)


class SyncTest(unittest.TestCase):
    def config(self):
        return {
            "fo_consumption": {
                "engine_power_channel_description_value": "Engine Power",
                "display_engines": [{
                    "display_engine": 1, "source_engine": 0, "power_source_engine": 1,
                    "inlet_channel_description": "D.O Inlet Flow DG#1",
                    "outlet_channel_description": "D.O Outlet Flow DG#1",
                    "power_channel_description": "Engine Power",
                }],
            },
            "signals": {
                "alarm.engine_1_signal_1": {
                    "label": "Overspeed", "source_type": "discrete_input", "address": 10001, "unit": "state",
                    "history": {"channel_description": "Overspeed [DI 10001]"},
                },
                "engine_1.engine_power": {"label": "Engine Power", "source_type": "holding_register", "address": 40038, "scale": 1},
                "engine_1.do_engine_inlet_flow": {
                    "label": "DO Engine Inlet Flow", "source_type": "holding_register", "address": 40053,
                    "data_type": "int32", "register_count": 2, "scale": 1,
                    "history": {"aliases": [{"engine": 0, "channel_description": "D.O Inlet Flow DG#1"}]},
                },
                "pid.do_line_signal": {"label": "DO_line_signal", "source_type": "discrete_input", "address": 11629},
            },
            "pages": {
                "alarm": {"bits": [{"signal": "alarm.engine_1_signal_1", "key": "a", "label": "Overspeed"}]},
                "pid": {"digitals": [{"signal": "pid.do_line_signal", "key": "b", "label": "DO_line_signal"}]},
            },
        }

    def csv_rows(self):
        return rows(
            ("discrete_input", 10001, "D/G#1 Over Speed"),
            ("holding_register", 40038, "D/G#1 Engine Power"),
            ("holding_register", 40053, "D/G#1 DO Engine Inlet Flow (H)"),
            ("holding_register", 40054, "D/G#1 DO Engine Inlet Flow (L)"),
            ("discrete_input", 11629, "Pressure switch for DO piping"),
            ("discrete_input", 10094, "No.1 HT Radiator Fan Motor - Running"),
            ("discrete_input", 11846, "Heat trace No.1"),
            ("discrete_input", 10033, "D/G#1 Level switch for C.W. expansion tank"),
            ("discrete_input", 10034, "D/G#1 Level switch for C.W. expansion tank"),
        )

    def test_labels_new_signals_and_history(self):
        config = self.config()
        report = signal_sync.sync(config, self.csv_rows())
        signals = config["signals"]

        self.assertEqual(signals["alarm.engine_1_signal_1"]["label"], "Over speed")
        self.assertNotIn("history", signals["alarm.engine_1_signal_1"])
        self.assertEqual(signals["engine_1.do_engine_inlet_flow"]["label"], "DO engine inlet flow")
        self.assertNotIn("history", signals["engine_1.do_engine_inlet_flow"])
        self.assertEqual(signals["pid.do_line_signal"]["label"], "Pressure switch for DO piping")

        self.assertEqual(signals["devices.engine_1_ht_radiator_fan_motor_running"]["label"], "No.1 HT radiator fan motor - running")
        self.assertEqual(signals["devices.heat_trace_no_1"]["address"], 11846)
        self.assertNotIn("engine_1.do_engine_inlet_flow_l", signals)  # low word belongs to the int32 signal
        self.assertEqual(
            sorted(signals[s]["label"] for s in report["added"] if "expansion" in s),
            ["Level switch for CW expansion tank (1)", "Level switch for CW expansion tank (2)"],
        )

        renames = {(r["from"]["engine"], r["from"]["channel"]): (r["to"]["engine"], r["to"]["channel"]) for r in report["renames"]}
        self.assertEqual(renames[(1, "Overspeed [DI 10001]")], (1, "Over speed"))
        self.assertEqual(renames[(0, "D.O Inlet Flow DG#1")], (1, "DO engine inlet flow"))

        engine = config["fo_consumption"]["display_engines"][0]
        self.assertEqual(engine["source_engine"], 1)
        self.assertEqual(engine["inlet_channel_description"], "DO engine inlet flow")
        self.assertEqual(engine["power_channel_description"], "Engine power")

    def test_page_labels_come_from_signals_except_svg_ids(self):
        config = self.config()
        signal_sync.sync(config, self.csv_rows())
        resolved = resolve_signals(config["pages"], config["signals"])
        self.assertEqual(resolved["alarm"]["bits"][0]["label"], "Over speed")
        self.assertEqual(resolved["pid"]["digitals"][0]["label"], "DO_line_signal")

    def test_engine_prefix_is_corrected_in_other_engine_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "map.csv"
            path.write_text("data_type,address,label\nHolding Registers,40114,D/G#1 T/C Inlet Temp\n", encoding="utf-8")
            self.assertEqual(signal_sync.read_csv(path)[0]["label"], "D/G#2 T/C Inlet Temp")

    def test_merge_renames_chains_previous_syncs(self):
        previous = [{"from": {"engine": 1, "channel": "A"}, "to": {"engine": 1, "channel": "B"}}]
        new = [{"from": {"engine": 1, "channel": "B"}, "to": {"engine": 1, "channel": "C"}}]
        merged = signal_sync.merge_renames(previous, new)
        self.assertIn({"from": {"engine": 1, "channel": "A"}, "to": {"engine": 1, "channel": "C"}}, merged)
        self.assertIn({"from": {"engine": 1, "channel": "B"}, "to": {"engine": 1, "channel": "C"}}, merged)


class MigrateHistoryTest(unittest.TestCase):
    def test_renames_rows_and_drops_duplicates(self):
        with tempfile.TemporaryDirectory() as temp:
            database = Path(temp) / "history.db"
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute(
                    'CREATE TABLE "database" ("Engine" INTEGER, "Channel Description" TEXT, "Timestamp" TEXT, '
                    '"Value" REAL, "Unit" TEXT, UNIQUE ("Engine", "Channel Description", "Timestamp"))'
                )
                connection.executemany('INSERT INTO "database" VALUES (?, ?, ?, ?, ?)', [
                    (1, "DO Engine Inlet Flow", "t1", 5, "L/h"),
                    (0, "D.O Inlet Flow DG#1", "t1", 5, "L/H"),   # same reading via the old alias
                    (0, "D.O Inlet Flow DG#1", "t0", 4, "L/H"),   # only recorded under the alias
                ])
            renames = [
                {"from": {"engine": 1, "channel": "DO Engine Inlet Flow"}, "to": {"engine": 1, "channel": "DO engine inlet flow"}},
                {"from": {"engine": 0, "channel": "D.O Inlet Flow DG#1"}, "to": {"engine": 1, "channel": "DO engine inlet flow"}},
            ]
            self.assertEqual(signal_sync.migrate_history(database, "database", renames, dry_run=True)["matched"], 3)
            counts = signal_sync.migrate_history(database, "database", renames)
            self.assertEqual(counts["duplicates_removed"], 1)
            with closing(sqlite3.connect(database)) as connection, connection:
                stored = connection.execute(
                    'SELECT "Engine", "Channel Description", "Timestamp" FROM "database" ORDER BY "Timestamp"'
                ).fetchall()
            self.assertEqual(stored, [(1, "DO engine inlet flow", "t0"), (1, "DO engine inlet flow", "t1")])
            self.assertEqual(signal_sync.migrate_history(database, "database", renames)["matched"], 0)  # idempotent


class BackfillAddressTest(unittest.TestCase):
    def test_old_table_gets_column_and_addresses(self):
        with tempfile.TemporaryDirectory() as temp:
            database = Path(temp) / "history.db"
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute('CREATE TABLE "database" ("Engine" INTEGER, "Channel Description" TEXT, '
                                   '"Timestamp" TEXT, "Value" REAL, "Unit" TEXT)')
                connection.executemany('INSERT INTO "database" VALUES (?, ?, ?, ?, ?)', [
                    (1, "Engine power", "t0", 500, "kW"), (2, "Engine power", "t0", 400, "kW"), (0, "Other", "t0", 1, "-"),
                ])
            points = [(1, "Engine power", 40038), (2, "Engine power", 40138)]
            self.assertEqual(signal_sync.backfill_addresses(database, "database", points, dry_run=True), 2)
            self.assertEqual(signal_sync.backfill_addresses(database, "database", points), 2)
            with closing(sqlite3.connect(database)) as connection:
                stored = connection.execute('SELECT "Engine", "Address" FROM "database" ORDER BY "Engine"').fetchall()
            self.assertEqual(stored, [(0, None), (1, 40038), (2, 40138)])
            self.assertEqual(signal_sync.backfill_addresses(database, "database", points), 0)  # idempotent


class ProjectConfigTest(unittest.TestCase):
    def test_every_labelled_signal_has_a_unique_history_channel(self):
        signals = config_store.snapshot()["signals"]
        channels = {}
        for signal_id, signal in signals.items():
            if not signal.get("history", {}).get("enabled", True):
                continue
            key = (signal_sync.signal_engine(signal_id), signal["label"])
            self.assertNotIn(key, channels, f"{signal_id} and {channels.get(key)} share a history channel")
            channels[key] = signal_id

    def test_renames_file_is_valid(self):
        path = config_store.CONFIG_SOURCE / "history_renames.json"
        for item in json.loads(path.read_text(encoding="utf-8")):
            self.assertEqual(set(item), {"from", "to"})


if __name__ == "__main__":
    unittest.main()
