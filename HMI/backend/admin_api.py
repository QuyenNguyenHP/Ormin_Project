"""Admin login, Modbus connection settings and signal address editing."""
from __future__ import annotations

import hmac
from typing import Any

from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash

import config_store
from signal_config import editable_address_nodes, reference_nodes

admin_api = Blueprint("admin_api", __name__)
config_lock = config_store.lock


def load_config() -> dict[str, Any]:
    return config_store.load()


def write_config(config: dict[str, Any]) -> None:
    config_store.save(config)


def credentials() -> dict[str, Any]:
    stored = config_store.snapshot().get("admin_credentials", {})
    if not isinstance(stored.get("username"), str) or not (
        isinstance(stored.get("password_hash"), str) or isinstance(stored.get("password"), str)
    ):
        raise RuntimeError("admin_credentials must define username and password_hash.")
    return stored


def check_credentials(username: str, password: str) -> bool:
    stored = credentials()
    valid_user = hmac.compare_digest(username, stored["username"])
    if isinstance(stored.get("password_hash"), str):
        valid_password = check_password_hash(stored["password_hash"], password)
    else:  # legacy plain-text entry; run `python manage.py set-password` to upgrade
        valid_password = hmac.compare_digest(password, stored["password"])
    return valid_user and valid_password


DEFAULT_PASSWORD = "admin123"


def uses_default_password() -> bool:
    """True while the factory password still works (warned about at startup)."""
    try:
        return check_credentials(credentials()["username"], DEFAULT_PASSWORD)
    except RuntimeError:
        return False


def is_admin() -> bool:
    return bool(session.get("is_admin"))


def require_admin() -> tuple[Any, int] | None:
    if not is_admin():
        return jsonify({"error": "Admin login is required."}), 401
    return None


def validate_modbus(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Request body must be a JSON object.")

    host = str(payload.get("host", "")).strip()
    if not host or len(host) > 255 or any(character.isspace() for character in host):
        raise ValueError("Host must be a valid IP address or hostname.")

    def integer(name: str, minimum: int, maximum: int) -> int:
        value = payload.get(name)
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a number.")
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be a number.") from exc
        if parsed < minimum or parsed > maximum:
            raise ValueError(f"{name} must be between {minimum} and {maximum}.")
        return parsed

    def decimal(name: str, minimum: float, maximum: float) -> float:
        value = payload.get(name)
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a number.")
        try:
            parsed = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} must be a number.") from exc
        if not minimum <= parsed <= maximum:
            raise ValueError(f"{name} must be between {minimum} and {maximum}.")
        return parsed

    return {
        "host": host,
        "port": integer("port", 1, 65535),
        "unit_id": integer("unit_id", 0, 247),
        "timeout_seconds": decimal("timeout_seconds", 0.1, 120),
        "poll_interval_ms": integer("poll_interval_ms", 100, 3_600_000),
    }


@admin_api.post("/api/admin/login")
def login() -> Any:
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username", ""))
    if not check_credentials(username, str(payload.get("password", ""))):
        return jsonify({"error": "Invalid username or password."}), 401
    session.clear()
    session["is_admin"] = True
    session["username"] = username
    return jsonify({"authenticated": True, "username": username})


@admin_api.get("/api/admin/session")
def get_session() -> Any:
    username = credentials()["username"] if is_admin() else None
    return jsonify({"authenticated": is_admin(), "username": username})


@admin_api.delete("/api/admin/session")
def logout() -> Any:
    session.clear()
    return jsonify({"authenticated": False})


@admin_api.get("/api/admin/modbus")
def get_modbus_config() -> Any:
    denied = require_admin()
    if denied:
        return denied
    return jsonify({"modbus": load_config()["modbus"]})


@admin_api.put("/api/admin/modbus")
def update_modbus_config() -> Any:
    denied = require_admin()
    if denied:
        return denied
    try:
        modbus_config = validate_modbus(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    with config_lock:
        config = load_config()
        config["modbus"] = modbus_config
        write_config(config)
    return jsonify({"modbus": modbus_config, "message": "Modbus configuration saved."})


def address_rows(config):
    usages = {}
    signals = config.get("signals", {})
    for path, node in reference_nodes(config.get("pages", {})):
        default_label = signals.get(node["signal"], {}).get("label", node.get("key", ""))
        usages.setdefault(node["signal"], []).append({
            "path": path, "page": path.split("/")[1],
            "label": node.get("label", default_label), "key": node.get("key", ""),
        })
    rows = []
    for path, node in editable_address_nodes(config):
        shared = path.startswith("signals/")
        signal_id = path.removeprefix("signals/") if shared else None
        used_by = usages.get(signal_id, []) if shared else [{
            "path": path, "page": path.split("/")[1],
            "label": node.get("label", ""), "key": node.get("key", ""),
        }]
        pages = sorted({usage["page"] for usage in used_by})
        rows.append({
            "path": path, "signal_id": signal_id, "pages": pages, "page": ", ".join(pages),
            "usages": used_by, "label": node.get("label", node.get("key", signal_id or path)),
            "key": signal_id or node.get("key", ""), "source_type": node["source_type"],
            "address": node["address"], "register_count": node.get("register_count", 1),
        })
    return rows


@admin_api.get("/api/admin/addresses")
def get_addresses():
    denied = require_admin()
    if denied:
        return denied
    return jsonify({"addresses": address_rows(load_config())})


@admin_api.put("/api/admin/addresses")
def update_addresses():
    denied = require_admin()
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("changes"), list) or not payload["changes"]:
        return jsonify({"error": "Provide a non-empty changes list."}), 400
    with config_lock:
        config = load_config()
        nodes = dict(editable_address_nodes(config))
        seen = set()
        for change in payload["changes"]:
            if not isinstance(change, dict) or not isinstance(change.get("path"), str):
                return jsonify({"error": "Each change requires a mapping path."}), 400
            path = change["path"]
            if path not in nodes or path in seen:
                return jsonify({"error": f"Unknown or duplicate mapping: {path}"}), 400
            seen.add(path)
            node = nodes[path]
            if change.get("previous_address") != node["address"]:
                return jsonify({"error": "Addresses changed since loading. Reload before saving."}), 409
            address = change.get("address")
            start = {"holding_register": 40001, "discrete_input": 10001}.get(node["source_type"])
            count = int(node.get("register_count", 1)) if node["source_type"] == "holding_register" else 1
            if start is None or type(address) is not int or not start <= address <= start + 65536 - count:
                return jsonify({"error": f"Invalid address for {path}; use visible Modbus notation and a valid register span."}), 400
            node["address"] = address
        write_config(config)
    return jsonify({"addresses": address_rows(config), "message": "Addresses saved. All pages using these signals update on the next data poll."})
