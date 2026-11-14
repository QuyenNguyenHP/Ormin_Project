import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask

import config_store
import modbus_api
import modbus_core


class FakeResponse:
    def __init__(self, registers=None, bits=None, error=False):
        self.registers = registers or []
        self.bits = bits or []
        self.error = error

    def isError(self):
        return self.error


class FakeClient:
    """Holding register value = visible address - 40000; bit = address is even."""

    def __init__(self, fail_from=None):
        self.calls = []
        self.fail_from = fail_from

    def read_holding_registers(self, address, count, slave):
        self.calls.append(("hr", address, count))
        if self.fail_from is not None and address + 40001 >= self.fail_from:
            return FakeResponse(error=True)
        return FakeResponse(registers=[address + 1 + i for i in range(count)])

    def read_discrete_inputs(self, address, count, slave):
        self.calls.append(("di", address, count))
        return FakeResponse(bits=[(address + 10001 + i) % 2 == 0 for i in range(count)] + [False] * 8)


class AddressHelpersTests(unittest.TestCase):
    def test_grouping_and_splitting(self):
        self.assertEqual(modbus_core.group_contiguous_addresses([40003, 40001, 40002, 40010, 40002]),
                         [(40001, 40003), (40010, 40010)])
        self.assertEqual(modbus_core.split_address_group(1, 300, 125), [(1, 125), (126, 250), (251, 300)])

    def test_reads_are_batched_into_contiguous_requests(self):
        client = FakeClient()
        mappings = [
            {"source_type": "holding_register", "address": 40001, "register_count": 2},
            {"source_type": "holding_register", "address": 40003},
            {"source_type": "holding_register", "address": 40100},
            {"source_type": "discrete_input", "address": 10001},
            {"source_type": "discrete_input", "address": 10002},
        ]
        data = modbus_core.read_mappings(client, 1, mappings)
        self.assertEqual(client.calls, [("hr", 0, 3), ("hr", 99, 1), ("di", 0, 2)])
        self.assertEqual(data.holding, {40001: 1, 40002: 2, 40003: 3, 40100: 100})
        self.assertEqual(data.discrete, {10001: 0, 10002: 1})


class DecodeTests(unittest.TestCase):
    def data(self, **holding):
        return modbus_core.ReadResult(holding={int(k[1:]): v for k, v in holding.items()}, discrete={10001: 1})

    def test_scale_precision_and_integer_result(self):
        data = self.data(a40001=1234)
        self.assertEqual(modbus_core.decode({"source_type": "holding_register", "address": 40001, "scale": 0.1, "precision": 1}, data), 123.4)
        self.assertEqual(modbus_core.decode({"source_type": "holding_register", "address": 40001, "scale": 0.5}, data), 617)

    def test_int32_and_uint32(self):
        data = self.data(a40001=0xFFFF, a40002=0xFFFE)
        signed = {"source_type": "holding_register", "address": 40001, "register_count": 2, "data_type": "int32"}
        unsigned = {**signed, "data_type": "uint32"}
        self.assertEqual(modbus_core.decode(signed, data), -2)
        self.assertEqual(modbus_core.decode(unsigned, data), 0xFFFFFFFE)

    def test_discrete_input_is_bool(self):
        self.assertIs(modbus_core.decode({"source_type": "discrete_input", "address": 10001}, self.data()), True)

    def test_unsupported_layout_raises(self):
        mapping = {"source_type": "holding_register", "address": 40001, "register_count": 3}
        with self.assertRaises(ValueError):
            modbus_core.decode(mapping, self.data(a40001=1, a40002=2, a40003=3))

    def test_failed_range_is_isolated_in_non_strict_mode(self):
        mappings = [
            {"source_type": "holding_register", "address": 40001},
            {"source_type": "holding_register", "address": 40500},
        ]
        data = modbus_core.read_mappings(FakeClient(fail_from=40500), 1, mappings, strict=False)
        data.require([mappings[0]])
        with self.assertRaisesRegex(RuntimeError, "Failed to read holding registers 40500-40500"):
            data.require([mappings[1]])
        with self.assertRaises(RuntimeError):
            modbus_core.read_mappings(FakeClient(fail_from=40500), 1, mappings, strict=True)


class LivePollerTests(unittest.TestCase):
    def test_poll_once_records_data_and_errors(self):
        result = modbus_core.ReadResult(holding={40001: 5})
        poller = modbus_core.LivePoller(lambda: {"poll_interval_ms": 1000}, lambda: [], reader=lambda s, m: result)
        poller.poll_once()
        data, error, updated = poller._data, poller._error, poller._updated_at
        self.assertIs(data, result)
        self.assertIsNone(error)
        self.assertIsNotNone(updated)

        def broken(settings, mappings):
            raise ConnectionError("PLC offline")

        poller._reader = broken
        poller.poll_once()
        self.assertIsNone(poller._data)
        self.assertEqual(poller._error, "PLC offline")

    def test_background_thread_serves_latest_snapshot(self):
        reads = []

        def reader(settings, mappings):
            reads.append(time.time())
            return modbus_core.ReadResult(holding={40001: len(reads)})

        poller = modbus_core.LivePoller(lambda: {"poll_interval_ms": 50}, lambda: [], reader=reader)
        data, error, _ = poller.latest(wait_seconds=2)
        self.assertIsNone(error)
        self.assertGreaterEqual(data.holding[40001], 1)
        time.sleep(0.3)
        self.assertGreater(len(reads), 2)


class LivePageApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "config.json"
        path.write_text(json.dumps({
            "modbus": {"host": "plc", "port": 502, "unit_id": 1, "timeout_seconds": 1, "poll_interval_ms": 1000},
            "signals": {
                "power": {"source_type": "holding_register", "address": 40001, "scale": 0.1},
                "running": {"source_type": "discrete_input", "address": 10001},
            },
            "pages": {"engine": {
                "metric_thresholds": {"power": {"warning": 50, "alarm": 80}},
                "power": {"signal": "power", "label": "Power"},
                "running": {"signal": "running"},
            }},
        }), encoding="utf-8")
        for target, name, value in ((config_store, "CONFIG_SOURCE", path),):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        app = Flask(__name__)
        app.register_blueprint(modbus_api.modbus_api)
        self.client = app.test_client()

    def latest(self, data=None, error=None, age=0.0):
        return patch.object(modbus_api.poller, "latest", return_value=(data, error, time.time() - age))

    def test_page_payload_uses_snapshot_and_thresholds(self):
        data = modbus_core.ReadResult(holding={40001: 600}, discrete={10001: 1})
        with self.latest(data):
            body = self.client.get("/api/engine").json
        self.assertEqual(body["sections"]["power"], {"label": "Power", "key": "power", "warning": 50, "alarm": 80, "value": 60, "state": "warning"})
        self.assertEqual(body["sections"]["running"], {"key": "running", "value": True})
        self.assertEqual(body["meta"]["pollIntervalMs"], 1000)

    def test_errors_unknown_page_and_stale_data(self):
        with self.latest(error="Unable to connect"):
            self.assertEqual(self.client.get("/api/engine").status_code, 500)
            self.assertFalse(self.client.get("/api/modbus-status").json["connected"])
        with self.latest(modbus_core.ReadResult(holding={40001: 1}, discrete={10001: 0}), age=3600):
            response = self.client.get("/api/engine")
            self.assertEqual(response.status_code, 500)
            self.assertIn("stale", response.json["error"])
        self.assertEqual(self.client.get("/api/unknown").status_code, 404)

    def test_debug_snapshot_requires_admin(self):
        self.assertEqual(self.client.get("/api/debug/modbus-snapshot").status_code, 401)


class ConfigStoreTests(unittest.TestCase):
    def test_split_directory_round_trip_writes_only_changed_files(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "config"
            config = {"modbus": {"host": "a"}, "signals": {"s": {"source_type": "discrete_input", "address": 10001}}, "pages": {"p": {"x": {"signal": "s"}}}}
            config_store.save(config, source)
            self.assertEqual(sorted(p.name for p in source.iterdir()), ["pages.json", "settings.json", "signals.json"])
            self.assertEqual(config_store.load(source), config)
            before = {p.name: p.stat().st_mtime_ns for p in source.iterdir()}
            time.sleep(0.02)
            config["modbus"]["host"] = "b"
            config_store.save(config, source)
            after = {p.name: p.stat().st_mtime_ns for p in source.iterdir()}
            self.assertNotEqual(before["settings.json"], after["settings.json"])
            self.assertEqual(before["signals.json"], after["signals.json"])
            self.assertEqual(config_store.base_dir(source), Path(directory))

    def test_cache_reloads_after_external_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"modbus": {"host": "a"}}), encoding="utf-8")
            with patch.object(config_store, "CONFIG_SOURCE", path):
                self.assertEqual(config_store.snapshot()["modbus"]["host"], "a")
                time.sleep(0.02)
                path.write_text(json.dumps({"modbus": {"host": "bb"}}), encoding="utf-8")
                self.assertEqual(config_store.snapshot()["modbus"]["host"], "bb")


if __name__ == "__main__":
    unittest.main()
