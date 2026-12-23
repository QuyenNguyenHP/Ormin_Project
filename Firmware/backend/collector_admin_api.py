"""Authenticated process controls for history collection and fuel calculation."""

from __future__ import annotations

import atexit
import os
import signal
import subprocess
import sys
import time
from collections import deque
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Event, RLock, Thread
from typing import Any

from flask import Blueprint, jsonify, request

import config_store
from data_collector import delivery, stability
from admin_api import require_admin


BASE_DIR = Path(__file__).resolve().parent
COLLECTOR_DIR = BASE_DIR / "data_collector"
COLLECTOR_SCRIPT = COLLECTOR_DIR / "modbus_csv_db_collector.py"
DELIVERY_SCRIPT = COLLECTOR_DIR / "delivery.py"
FUEL_SCRIPT = COLLECTOR_DIR / "daily_fuel_consumption.py"
# None = the shared backend configuration; tests may point this at a file.
COLLECTOR_CONFIG: Path | None = None
collector_admin_api = Blueprint("collector_admin_api", __name__)


def load_collector_settings() -> dict[str, Any]:
    config = config_store.snapshot(COLLECTOR_CONFIG)["data_collector"]
    output = config.get("output", {})
    return {
        "delivery": delivery.with_defaults(config.get("delivery", {})),
        "auto_start": bool(config.get("auto_start", False)),
        "collection_interval_seconds": int(
            config.get("modbus", {}).get("poll_interval_seconds", 30)
        ),
        "retention_days": config_store.retention_days(output),
        "csv_directory": str(delivery.csv_storage(output)),
    }


def validate_collector_settings(payload: Any, current: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Request body must be a JSON object.")
    interval = delivery.validate_integer(
        payload.get("collection_interval_seconds"), "Collection interval (seconds)", 86400
    )
    if "csv_directory" in payload and payload["csv_directory"] != current["csv_directory"]:
        raise ValueError("CSV storage directory is read-only.")
    settings = {"collection_interval_seconds": interval}
    if "delivery" in payload:
        incoming = payload["delivery"]
        if not isinstance(incoming, dict):
            raise ValueError("Invalid delivery settings.")
        for key in ("queue_directory", "archive_directory", "recipient", "prefix"):
            if key in incoming and incoming[key] != current["delivery"][key]:
                raise ValueError(f"{key} is read-only.")
        settings["delivery"] = delivery.validate({**current["delivery"], **incoming})
    return settings


def _update_collector_config(mutator) -> None:
    with config_store.lock:
        config = config_store.load(COLLECTOR_CONFIG)
        mutator(config["data_collector"])
        config_store.save(config, COLLECTOR_CONFIG)


def save_collector_settings(settings: dict[str, Any]) -> None:
    def apply(collector: dict[str, Any]) -> None:
        collector.setdefault("modbus", {})["poll_interval_seconds"] = settings["collection_interval_seconds"]
        if "delivery" in settings:
            collector["delivery"] = settings["delivery"]
    _update_collector_config(apply)


def save_collector_auto_start(enabled: bool) -> None:
    """Persist whether collection should run whenever the backend starts."""
    _update_collector_config(lambda collector: collector.__setitem__("auto_start", enabled))


def metrics_dir():
    return Path(stability.METRICS_DIR or BASE_DIR / "instance" / "stability").resolve()


class ManagedProcess:
    """Own one child process and retain a small, bounded output history."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.lock = RLock()
        self.process: subprocess.Popen[str] | None = None
        self.started_at: str | None = None
        self.finished_at: str | None = None
        self.last_exit_code: int | None = None
        self.output: deque[str] = deque(maxlen=200)

    @staticmethod
    def timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _finish(self, process: subprocess.Popen[str]) -> None:
        exit_code = process.poll()
        if exit_code is None:
            return
        with self.lock:
            if self.process is process:
                self.last_exit_code = exit_code
                self.finished_at = self.finished_at or self.timestamp()

    def _read_output(self, process: subprocess.Popen[str]) -> None:
        if process.stdout is not None:
            for line in process.stdout:
                text = line.rstrip()
                if text:
                    with self.lock:
                        if self.process is process:
                            self.output.append(text)
        process.wait()
        self._finish(process)

    def start(self, command: list[str]) -> subprocess.Popen[str]:
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                raise RuntimeError(f"{self.name} is already running.")

            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.output.clear()
            self.last_exit_code = None
            self.finished_at = None
            self.process = subprocess.Popen(
                command,
                cwd=COLLECTOR_DIR,
                env={**os.environ, "ORMIN_METRICS_DIR": str(metrics_dir())},
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creation_flags,
                start_new_session=os.name == "posix",
            )
            self.started_at = self.timestamp()
            process = self.process

        Thread(target=self._read_output, args=(process,), daemon=True).start()
        return process

    def stop(self) -> bool:
        with self.lock:
            process = self.process
            if process is None or process.poll() is not None:
                if process is not None:
                    self._finish(process)
                return False
            if os.name == "posix":
                # Stop any active GPG/SCP subprocess along with its worker.
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            else:
                process.terminate()

        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        self._finish(process)
        return True

    def status(self) -> dict[str, Any]:
        with self.lock:
            process = self.process
            if process is not None:
                self._finish(process)
            running = process is not None and process.poll() is None
            return {
                "running": running,
                "pid": process.pid if running else None,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "last_exit_code": self.last_exit_code,
                "output": list(self.output),
            }


history_collector = ManagedProcess("Data collector")
file_sender = ManagedProcess("File delivery")
fuel_calculator = ManagedProcess("Fuel calculation")


FUEL_INTERVAL = timedelta(hours=8)
fuel_shutdown = Event()
next_fuel_run: datetime | None = None


def fuel_command() -> list[str]:
    return [sys.executable, "-u", str(FUEL_SCRIPT)]


def fuel_schedule(marker: Path) -> None:
    """Persist successful automatic runs independently of manual recalculations."""
    global next_fuel_run
    try:
        last = datetime.fromtimestamp(marker.stat().st_mtime, timezone.utc)
        next_fuel_run = last + FUEL_INTERVAL
    except OSError:
        next_fuel_run = datetime.now(timezone.utc)

    while not fuel_shutdown.is_set():
        remaining = (next_fuel_run - datetime.now(timezone.utc)).total_seconds()
        if remaining > 0:
            fuel_shutdown.wait(min(remaining, 60))
            continue
        try:
            with fuel_calculator.lock:
                if fuel_shutdown.is_set():
                    return
                process = fuel_calculator.start(fuel_command())
                next_fuel_run = None
            code = process.wait()
            if code == 0:
                next_fuel_run = datetime.now(timezone.utc) + FUEL_INTERVAL
                marker.touch()
            elif code < 0:
                # Respect an operator stopping the active calculation.
                next_fuel_run = datetime.now(timezone.utc) + FUEL_INTERVAL
            else:
                next_fuel_run = datetime.now(timezone.utc) + timedelta(minutes=5)
        except RuntimeError:
            # A manual calculation owns the process slot.
            next_fuel_run = datetime.now(timezone.utc) + timedelta(minutes=1)
        except OSError as exc:
            print(f"Fuel schedule: {exc}", flush=True)
            if next_fuel_run is None or next_fuel_run <= datetime.now(timezone.utc):
                next_fuel_run = datetime.now(timezone.utc) + timedelta(minutes=5)


def initialize_fuel_schedule() -> None:
    database = config_store.resolve_path(config_store.snapshot()["database_path"])
    marker = database.with_name(f".{database.name}.fuel-last-success")
    Thread(target=fuel_schedule, args=(marker,), daemon=True, name="fuel-schedule").start()


def collector_command(script: Path = COLLECTOR_SCRIPT) -> list[str]:
    return [
        sys.executable,
        "-u",
        str(script),
        "--config",
        str(COLLECTOR_CONFIG or config_store.CONFIG_SOURCE),
    ]


def start_sender():
    if not DELIVERY_SCRIPT.is_file():
        raise FileNotFoundError(f"Delivery script not found: {DELIVERY_SCRIPT}")
    file_sender.start(collector_command(DELIVERY_SCRIPT))


def initialize_delivery_auto_start():
    try:
        if load_collector_settings()["delivery"]["enabled"] and not file_sender.status()["running"]:
            start_sender()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Unable to start file delivery: {exc}", flush=True)


def initialize_collector_auto_start() -> bool:
    """Start the collector after backend startup when the persisted option is enabled."""
    try:
        enabled = load_collector_settings()["auto_start"]
        if enabled and not history_collector.status()["running"]:
            history_collector.start(collector_command())
        return bool(enabled)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Unable to auto-start data collector: {exc}", flush=True)
        return False


def queue_root(settings):
    csv_directory = config_store.base_dir(COLLECTOR_CONFIG) / settings["csv_directory"]
    return delivery.queue_root(csv_directory, settings["delivery"])


def combined_status() -> dict[str, Any]:
    settings = load_collector_settings()
    scheduled = next_fuel_run
    return {
        "collector": history_collector.status(),
        "fuel_calculation": {
            **fuel_calculator.status(),
            "next_run": scheduled.isoformat() if scheduled else None,
        },
        "settings": settings,
        "delivery_status": delivery.status(queue_root(settings)),
        "sender": file_sender.status(),
    }


@collector_admin_api.get("/api/data-collector/log")
def collector_probe():
    """Preserve the stability timer probe without publishing process logs."""
    return jsonify({"collector": {"running": history_collector.status()["running"]}})


def worker_activity(name, now):
    try:
        return stability.worker_sample(metrics_dir(), name, {}, now)
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        return {}


def process_summary(worker):
    status = worker.status()
    return {key: status[key] for key in (
        "pid", "running", "started_at", "finished_at", "last_exit_code"
    )}


@collector_admin_api.get("/api/admin/health")
def get_health():
    denied = require_admin()
    if denied:
        return denied
    settings = load_collector_settings()
    try:
        cpu = stability.cpu_sample({})
    except (OSError, ValueError, AttributeError, IndexError):
        cpu = {}
    try:
        memory = stability.memory_sample()
    except (OSError, ValueError, KeyError, IndexError):
        memory = {}
    now = time.time()
    activity = worker_activity("collector", now)
    sent = worker_activity("sender", now)
    events = delivery.read_log(queue_root(settings))
    scheduled = next_fuel_run
    response = jsonify({
        "time": stability.iso(now),
        "cpu": cpu,
        "memory": memory,
        "backend_pid": os.getpid(),
        "collector": {
            **process_summary(history_collector),
            "auto_start": settings["auto_start"],
            "interval": settings["collection_interval_seconds"],
            "connected": activity.get("last_modbus_read_ok"),
            "retention_days": settings["retention_days"],
            "last_commit": activity.get("last_success_utc"),
            "last_event": activity.get("last_event_utc"),
        },
        "fuel": {
            **process_summary(fuel_calculator),
            "next_run": scheduled.isoformat() if scheduled else None,
        },
        "sender": {
            **process_summary(file_sender),
            "enabled": settings["delivery"]["enabled"],
            "last_sent": sent.get("last_success_utc"),
            "retrying": bool(events and events[-1].get("state") == "error"),
        },
    })
    response.cache_control.no_store = True
    return response


@collector_admin_api.get("/api/admin/data-collector/status")
def get_status() -> Any:
    denied = require_admin()
    if denied:
        return denied
    return jsonify(combined_status())


@collector_admin_api.put("/api/admin/data-collector/settings")
def update_collector_settings() -> Any:
    denied = require_admin()
    if denied:
        return denied
    if history_collector.status()["running"]:
        return jsonify({"error": "Stop data collection before changing its settings."}), 409
    try:
        with config_store.lock:
            current = load_collector_settings()
            settings = validate_collector_settings(request.get_json(silent=True), current)
            root = queue_root(current)
            if any((root / "pending").glob("*")) or any((root / "inbox").glob("*.csv")):
                new = settings.get("delivery", current["delivery"])
                if any(
                    new[key] != current["delivery"][key] for key in ("primary", "primary_port")
                ):
                    raise ValueError("Finish pending deliveries before changing the server.")
            updated = settings.get("delivery", current["delivery"])
            changed = updated != current["delivery"]
            was_running = file_sender.status()["running"]
            save_collector_settings(settings)
            if changed:
                if was_running:
                    file_sender.stop()
                if updated["enabled"] and (was_running or not current["delivery"]["enabled"]):
                    start_sender()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except (OSError, RuntimeError) as exc:
        return jsonify({"error": f"Unable to apply settings: {exc}"}), 500
    return jsonify({**combined_status(), "message": "Data collection settings saved."})


@collector_admin_api.post("/api/admin/file-delivery/start")
def start_file_delivery():
    denied = require_admin()
    if denied:
        return denied
    with config_store.lock:
        if not load_collector_settings()["delivery"]["enabled"]:
            return jsonify({"error": "Enable encrypted delivery and save settings first."}), 409
        try:
            start_sender()
        except RuntimeError as exc:
            return jsonify({"error": str(exc)}), 409
        except OSError as exc:
            return jsonify({"error": f"Unable to start file delivery: {exc}"}), 500
    return jsonify({**combined_status(), "message": "File delivery started."}), 201


@collector_admin_api.delete("/api/admin/file-delivery")
def pause_file_delivery():
    denied = require_admin()
    if denied:
        return denied
    with config_store.lock:
        file_sender.stop()
    return jsonify({**combined_status(), "message": "File delivery paused."})


@collector_admin_api.post("/api/admin/data-collector/start")
def start_collector() -> Any:
    denied = require_admin()
    if denied:
        return denied
    if not COLLECTOR_SCRIPT.is_file():
        return jsonify({"error": f"Collector script not found: {COLLECTOR_SCRIPT}"}), 500
    try:
        history_collector.start(collector_command())
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 409
    except OSError as exc:
        return jsonify({"error": f"Unable to start data collector: {exc}"}), 500
    return jsonify({**combined_status(), "message": "Data collection started."}), 201


@collector_admin_api.put("/api/admin/data-collector/auto-start")
def update_collector_auto_start() -> Any:
    denied = require_admin()
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("enabled"), bool):
        return jsonify({"error": "enabled must be true or false."}), 400

    enabled = payload["enabled"]
    try:
        save_collector_auto_start(enabled)
        running = history_collector.status()["running"]
        if enabled and not running:
            if not COLLECTOR_SCRIPT.is_file():
                raise OSError(f"Collector script not found: {COLLECTOR_SCRIPT}")
            history_collector.start(collector_command())
        elif not enabled and running:
            history_collector.stop()
    except (OSError, RuntimeError) as exc:
        return jsonify({"error": f"Unable to update automatic collection: {exc}"}), 500

    message = (
        "Automatic collection enabled and collector started."
        if enabled
        else "Automatic collection disabled and collector stopped."
    )
    return jsonify({**combined_status(), "message": message})


@collector_admin_api.delete("/api/admin/data-collector")
def stop_collector() -> Any:
    denied = require_admin()
    if denied:
        return denied
    stopped = history_collector.stop()
    message = "Data collection stopped." if stopped else "Data collector is not running."
    return jsonify({**combined_status(), "message": message})


@collector_admin_api.post("/api/admin/fuel-calculation/start")
def start_fuel_calculation() -> Any:
    denied = require_admin()
    if denied:
        return denied
    if not FUEL_SCRIPT.is_file():
        return jsonify({"error": f"Fuel calculation script not found: {FUEL_SCRIPT}"}), 500

    payload = request.get_json(silent=True) or {}
    selected_day = str(payload.get("day") or "").strip()
    command = fuel_command()
    if selected_day:
        try:
            date.fromisoformat(selected_day)
        except ValueError:
            return jsonify({"error": "Day must use YYYY-MM-DD format."}), 400
        command.extend(["--day", selected_day])

    try:
        fuel_calculator.start(command)
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 409
    except OSError as exc:
        return jsonify({"error": f"Unable to start fuel calculation: {exc}"}), 500
    return jsonify({**combined_status(), "message": "Fuel calculation started."}), 201


@collector_admin_api.delete("/api/admin/fuel-calculation")
def stop_fuel_calculation() -> Any:
    denied = require_admin()
    if denied:
        return denied
    stopped = fuel_calculator.stop()
    message = "Fuel calculation stopped." if stopped else "Fuel calculation is not running."
    return jsonify({**combined_status(), "message": message})


def stop_managed_processes() -> None:
    fuel_shutdown.set()
    file_sender.stop()
    history_collector.stop()
    fuel_calculator.stop()


atexit.register(stop_managed_processes)
