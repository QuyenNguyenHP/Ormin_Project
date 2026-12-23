import unittest
import json
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from flask import Flask

import collector_admin_api


class FakeProcess:
    def __init__(self):
        self.command = None
        self.running = False

    def start(self, command):
        self.command = command
        self.running = True

    def stop(self):
        was_running = self.running
        self.running = False
        return was_running

    def status(self):
        return {
            "running": self.running,
            "pid": 123 if self.running else None,
            "started_at": None,
            "finished_at": None,
            "last_exit_code": None,
            "output": [],
        }


class CollectorAdminApiTests(unittest.TestCase):
    def setUp(self):
        self.collector = FakeProcess()
        self.fuel = FakeProcess()
        self.sender = FakeProcess()
        sender_patch = patch.object(collector_admin_api, "file_sender", self.sender)
        sender_patch.start()
        self.addCleanup(sender_patch.stop)
        collector_patch = patch.object(
            collector_admin_api, "history_collector", self.collector
        )
        fuel_patch = patch.object(
            collector_admin_api, "fuel_calculator", self.fuel
        )
        collector_patch.start()
        fuel_patch.start()
        self.addCleanup(collector_patch.stop)
        self.addCleanup(fuel_patch.stop)

        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.collector_config = Path(self.temporary_directory.name) / "collector.json"
        self.collector_config.write_text(json.dumps({"signals": {"keep": {}}, "data_collector": {
            "modbus": {"poll_interval_seconds": 30},
            "auto_start": False,
            "output": {"csv_directory": "history"},
            "points": [],
        }}), encoding="utf-8")
        config_patch = patch.object(
            collector_admin_api, "COLLECTOR_CONFIG", self.collector_config
        )
        config_patch.start()
        self.addCleanup(config_patch.stop)

        app = Flask(__name__)
        app.secret_key = "test"
        app.register_blueprint(collector_admin_api.collector_admin_api)
        self.client = app.test_client()

    def authenticate(self):
        with self.client.session_transaction() as session:
            session["is_admin"] = True

    def test_authentication_is_required(self):
        for method, path in (
            ("get", "/api/admin/health"),
            ("get", "/api/admin/data-collector/status"),
            ("put", "/api/admin/data-collector/settings"),
            ("post", "/api/admin/data-collector/start"),
            ("put", "/api/admin/data-collector/auto-start"),
            ("delete", "/api/admin/data-collector"),
            ("post", "/api/admin/file-delivery/start"),
            ("delete", "/api/admin/file-delivery"),
            ("post", "/api/admin/fuel-calculation/start"),
            ("delete", "/api/admin/fuel-calculation"),
        ):
            with self.subTest(path=path):
                self.assertEqual(getattr(self.client, method)(path).status_code, 401)

    def test_public_probe_exposes_only_running_flag(self):
        self.collector.status = lambda: {
            "running": True,
            "pid": 123,
            "started_at": None,
            "finished_at": None,
            "last_exit_code": None,
            "output": ["older log", "latest log"],
        }
        response = self.client.get("/api/data-collector/log")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"collector": {"running": True}})

    def test_health_uses_worker_commits_and_limits_exposed_fields(self):
        self.authenticate()
        self.collector.running = True
        with patch.object(collector_admin_api, "metrics_dir", return_value=self.collector_config.parent / "metrics"), \
                patch.object(collector_admin_api.stability, "cpu_sample", return_value={"busy_pct": 7}):
            (self.collector_config.parent / "metrics").mkdir()
            (self.collector_config.parent / "metrics" / "collector.json").write_text(
                json.dumps({"last_success": 100, "connected": True}))
            response = self.client.get("/api/admin/health")
        self.assertTrue(response.cache_control.no_store)
        self.assertEqual(response.json["cpu"]["busy_pct"], 7)
        self.assertTrue(response.json["collector"]["running"])
        self.assertEqual(response.json["collector"]["last_commit"], "1970-01-01T00:01:40+00:00")
        self.assertNotIn("output", response.json["collector"])
        self.assertNotIn("settings", response.json)

    def test_managed_process_keeps_at_most_200_log_lines(self):
        process = collector_admin_api.ManagedProcess("Test process")
        process.output.extend(f"log {index}" for index in range(205))

        self.assertEqual(len(process.output), 200)
        self.assertEqual(process.output[0], "log 5")
        self.assertEqual(process.output[-1], "log 204")

    def test_start_collector_uses_backend_modbus_config(self):
        self.authenticate()
        response = self.client.post("/api/admin/data-collector/start")
        self.assertEqual(response.status_code, 201)
        self.assertTrue(self.collector.running)
        self.assertIn("--config", self.collector.command)
        self.assertEqual(self.collector.command[-1], str(self.collector_config))

    def test_collector_settings_are_validated_and_saved(self):
        self.authenticate()
        invalid = self.client.put(
            "/api/admin/data-collector/settings",
            json={"collection_interval_seconds": 0, "csv_directory": "history"},
        )
        self.assertEqual(invalid.status_code, 400)

        response = self.client.put(
            "/api/admin/data-collector/settings",
            json={"collection_interval_seconds": 15},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["settings"]["collection_interval_seconds"], 15)
        saved = json.loads(self.collector_config.read_text(encoding="utf-8"))
        self.assertEqual(saved["signals"], {"keep": {}})
        self.assertEqual(saved["data_collector"]["modbus"]["poll_interval_seconds"], 15)
        self.assertEqual(saved["data_collector"]["output"]["csv_directory"], "history")

    def test_delivery_identity_and_storage_are_read_only(self):
        self.authenticate()
        endpoint = "/api/admin/data-collector"
        settings = self.client.get(endpoint + "/status").json["settings"]
        self.assertEqual(settings["delivery"]["prefix"], "modbus_data")
        changed = {**settings, "csv_directory": "other"}
        response = self.client.put(endpoint + "/settings", json=changed)
        self.assertEqual(response.status_code, 400)
        self.assertIn("read-only", response.json["error"])
        self.assertEqual(self.client.get(endpoint + "/status").json["settings"]["csv_directory"], "history")
        for key in ("queue_directory", "archive_directory", "recipient", "prefix"):
            changed = {**settings, "delivery": {**settings["delivery"], key: "changed"}}
            response = self.client.put(endpoint + "/settings", json=changed)
            self.assertEqual(response.status_code, 400)
            self.assertIn("read-only", response.json["error"])

    def test_delivery_settings_and_pending_queue(self):
        self.authenticate()
        endpoint = "/api/admin/data-collector"
        settings = self.client.get(endpoint + "/status").json["settings"]
        self.assertFalse(settings["delivery"]["enabled"])
        self.assertEqual(settings["delivery"]["zip_interval_minutes"], 3)
        settings["collection_interval_seconds"] = "10"
        settings["delivery"]["zip_interval_minutes"] = "2.5"
        self.assertEqual(self.client.put(endpoint + "/settings", json=settings).status_code, 400)
        settings["delivery"]["zip_interval_minutes"] = "5"
        settings["delivery"].update(enabled=True, primary_port="2222", secondary="old@host:/data", secondary_port=22)
        saved = self.client.put(endpoint + "/settings", json=settings)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json["settings"]["delivery"]["primary_port"], 2222)
        self.assertNotIn("secondary", saved.json["settings"]["delivery"])
        self.assertNotIn("secondary_port", saved.json["settings"]["delivery"])
        inbox = self.collector_config.parent / "history" / ".delivery" / "inbox"
        inbox.mkdir(parents=True)
        (inbox / "sample.csv").touch()
        status = self.client.get(endpoint + "/status").json
        self.assertEqual(status["settings"]["collection_interval_seconds"], 10)
        self.assertEqual(status["settings"]["delivery"]["zip_interval_minutes"], 5)
        self.assertEqual(status["delivery_status"]["snapshots"], 1)
        settings["delivery"]["primary"] = "other@localhost:/incoming"
        self.assertEqual(self.client.put(endpoint + "/settings", json=settings).status_code, 400)

    def test_collector_settings_cannot_change_while_running(self):
        self.authenticate()
        self.collector.running = True
        response = self.client.put(
            "/api/admin/data-collector/settings",
            json={"collection_interval_seconds": 30, "csv_directory": "history"},
        )
        self.assertEqual(response.status_code, 409)

    def test_auto_start_is_persisted_and_controls_collector(self):
        self.authenticate()
        enabled = self.client.put(
            "/api/admin/data-collector/auto-start", json={"enabled": True}
        )
        self.assertEqual(enabled.status_code, 200)
        self.assertTrue(self.collector.running)
        self.assertTrue(enabled.json["settings"]["auto_start"])
        saved = json.loads(self.collector_config.read_text(encoding="utf-8"))
        self.assertTrue(saved["data_collector"]["auto_start"])

        disabled = self.client.put(
            "/api/admin/data-collector/auto-start", json={"enabled": False}
        )
        self.assertEqual(disabled.status_code, 200)
        self.assertFalse(self.collector.running)
        self.assertFalse(disabled.json["settings"]["auto_start"])

    def test_initialize_auto_start_starts_persisted_collector(self):
        config = json.loads(self.collector_config.read_text(encoding="utf-8"))
        config["data_collector"]["auto_start"] = True
        self.collector_config.write_text(json.dumps(config), encoding="utf-8")

        self.assertTrue(collector_admin_api.initialize_collector_auto_start())
        self.assertTrue(self.collector.running)

    def test_sender_and_collector_run_independently(self):
        self.authenticate()
        endpoint = "/api/admin/data-collector"
        sender = "/api/admin/file-delivery"
        self.assertEqual(self.client.post(sender + "/start").status_code, 409)
        settings = self.client.get(endpoint + "/status").json["settings"]
        settings["delivery"]["enabled"] = True
        saved = self.client.put(endpoint + "/settings", json=settings)
        self.assertTrue(saved.json["sender"]["running"])
        self.assertFalse(self.collector.running)
        self.assertIn(str(collector_admin_api.DELIVERY_SCRIPT), self.sender.command)
        self.client.post(endpoint + "/start")
        self.assertTrue(self.client.delete(sender).json["collector"]["running"])
        self.assertFalse(self.sender.running)
        self.assertEqual(self.client.post(sender + "/start").status_code, 201)
        self.assertTrue(self.client.delete(endpoint).json["sender"]["running"])
        self.sender.stop()
        collector_admin_api.initialize_delivery_auto_start()
        self.assertTrue(self.sender.running)
        self.assertFalse(self.collector.running)

    def test_automatic_fuel_run_and_restart(self):
        marker = self.collector_config.parent / "last-success"
        calculator = MagicMock()
        calculator.start.return_value.wait.return_value = 0
        with patch.object(collector_admin_api, "fuel_calculator", calculator), patch.object(
            collector_admin_api, "fuel_shutdown"
        ) as shutdown, patch.object(collector_admin_api, "next_fuel_run", None):
            shutdown.is_set.side_effect = [False, False, True]
            collector_admin_api.fuel_schedule(marker)
            calculator.start.assert_called_once_with(collector_admin_api.fuel_command())
            last = datetime.fromtimestamp(marker.stat().st_mtime, timezone.utc)
            shutdown.is_set.side_effect = [False, True]
            collector_admin_api.fuel_schedule(marker)
            self.assertEqual(collector_admin_api.next_fuel_run, last + timedelta(hours=8))
            self.assertEqual(calculator.start.call_count, 1)

    def test_manual_fuel_calculation_all_days(self):
        self.authenticate()
        response = self.client.post("/api/admin/fuel-calculation/start", json={"day": None})
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("--day", self.fuel.command)

    def test_fuel_calculation_validates_and_passes_day(self):
        self.authenticate()
        invalid = self.client.post(
            "/api/admin/fuel-calculation/start", json={"day": "23-09-2026"}
        )
        self.assertEqual(invalid.status_code, 400)

        response = self.client.post(
            "/api/admin/fuel-calculation/start", json={"day": "2026-09-23"}
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.fuel.command[-2:], ["--day", "2026-09-23"])


if __name__ == "__main__":
    unittest.main()
