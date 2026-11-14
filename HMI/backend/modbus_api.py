"""Live page payloads (/api/<page>) built from the background Modbus poller."""
from __future__ import annotations

import time
from typing import Any

from flask import Blueprint, jsonify

import config_store
import modbus_core
from admin_api import require_admin
from signal_config import mapping_nodes

modbus_api = Blueprint("modbus_api", __name__)
METADATA_KEYS = {"metric_thresholds"}


def modbus_settings() -> dict[str, Any]:
    return config_store.snapshot()["modbus"]


def all_page_mappings() -> list[dict[str, Any]]:
    """Every live mapping used by any page (the poller reads them all at once)."""
    return [node for _, node in mapping_nodes(config_store.resolved_pages())]


poller = modbus_core.LivePoller(modbus_settings, all_page_mappings)


def build_meta(settings: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = settings or modbus_settings()
    return {
        "host": settings["host"],
        "port": settings["port"],
        "unitId": settings["unit_id"],
        "pollIntervalMs": settings["poll_interval_ms"],
    }


def resolve_metric_state(value: Any, warning: Any = None, alarm: Any = None, direction: str = "high") -> str:
    """Return normal/warning/alarm for one numeric metric."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "normal"
    if direction == "low":
        if alarm is not None and number <= alarm:
            return "alarm"
        if warning is not None and number <= warning:
            return "warning"
        return "normal"
    if alarm is not None and number >= alarm:
        return "alarm"
    if warning is not None and number >= warning:
        return "warning"
    return "normal"


def build_item(mapping: dict[str, Any], data: modbus_core.ReadResult, thresholds: dict[str, Any], node_key: str | None) -> dict[str, Any]:
    item = {key: value for key, value in mapping.items() if key not in modbus_core.SIGNAL_FIELDS}
    key = item.get("key") if isinstance(item.get("key"), str) else node_key
    if isinstance(key, str):
        item.setdefault("key", key)
        for name in ("warning", "alarm", "direction"):
            if name in thresholds.get(key, {}) and name not in item:
                item[name] = thresholds[key][name]
    item["value"] = modbus_core.decode(mapping, data)
    if item.get("direction") in {"low", "high"} or item.get("warning") is not None or item.get("alarm") is not None:
        item["state"] = resolve_metric_state(item["value"], item.get("warning"), item.get("alarm"), item.get("direction", "high"))
    return item


def build_sections(node: Any, data: modbus_core.ReadResult, thresholds: dict[str, Any], node_key: str | None = None) -> Any:
    """Walk the page config and replace each mapping with its live value."""
    if isinstance(node, dict) and "source_type" in node and "address" in node:
        return build_item(node, data, thresholds, node_key)
    if isinstance(node, list):
        return [build_sections(item, data, thresholds) for item in node]
    if isinstance(node, dict):
        return {key: build_sections(value, data, thresholds, key) for key, value in node.items()}
    return node


def live_data() -> modbus_core.ReadResult:
    """Latest poller snapshot, or an error when the PLC is unreachable/stale."""
    settings = modbus_settings()
    data, error, updated_at = poller.latest(wait_seconds=float(settings.get("timeout_seconds", 3)) + 1)
    if error:
        raise ConnectionError(error)
    if data is None or updated_at is None:
        raise ConnectionError("Waiting for the first Modbus reading.")
    interval = float(settings.get("poll_interval_ms", 2000)) / 1000
    max_age = 3 * interval + 2 * float(settings.get("timeout_seconds", 3)) + 5
    if time.time() - updated_at > max_age:
        raise ConnectionError(f"Live data is stale (last update {int(time.time() - updated_at)} s ago).")
    return data


def build_page_payload(page_name: str) -> dict[str, Any]:
    page_config = config_store.resolved_pages().get(page_name)
    if page_config is None:
        raise KeyError(f"Unknown page configuration: {page_name}")
    data = live_data()
    data.require(node for _, node in mapping_nodes(page_config))
    thresholds = page_config.get("metric_thresholds", {})
    content = {key: value for key, value in page_config.items() if key not in METADATA_KEYS}
    return {"page": page_name, "sections": build_sections(content, data, thresholds), "meta": build_meta()}


@modbus_api.get("/api/debug/modbus-snapshot")
def get_debug_modbus_snapshot_route() -> Any:
    """Raw register/bit values from the latest poll (admin only)."""
    denied = require_admin()
    if denied:
        return denied
    try:
        data = live_data()
        return jsonify({
            "holdingRegisters": data.holding,
            "discreteInputs": data.discrete,
            "errors": [message for *_, message in data.errors],
            "meta": build_meta(),
        })
    except Exception as exc:  # pragma: no cover - runtime error surface
        return jsonify({"error": str(exc)}), 500


@modbus_api.get("/api/modbus-status")
def get_modbus_status_route() -> Any:
    """Connectivity as seen by the last poll (no extra connection to the PLC)."""
    settings = modbus_settings()
    data, error, updated_at = poller.latest(wait_seconds=float(settings.get("timeout_seconds", 3)) + 1)
    return jsonify({
        "connected": data is not None and not error,
        "error": error,
        "updatedAt": updated_at,
        "meta": build_meta(settings),
    })


@modbus_api.get("/api/health")
def get_health_route() -> Any:
    """Liveness for monitoring: the backend answers and the poller is running."""
    data, error, updated_at = poller.latest()
    age = None if updated_at is None else round(time.time() - updated_at, 1)
    return jsonify({
        "status": "ok",
        "modbus": {"connected": data is not None and not error, "error": error, "lastPollAgeSeconds": age},
        "simulated": modbus_core.simulation_enabled(),
    })


@modbus_api.get("/api/<page_name>")
def get_page_payload_route(page_name: str) -> Any:
    try:
        return jsonify(build_page_payload(page_name))
    except KeyError as exc:
        return jsonify({"error": str(exc).strip("'\"")}), 404
    except Exception as exc:  # pragma: no cover - runtime error surface
        return jsonify({"error": str(exc)}), 500
