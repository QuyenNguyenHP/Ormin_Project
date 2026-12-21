"""ORMIN HMI backend entry point.

Run ``python backend/app.py``. It serves on 0.0.0.0:8001 with Waitress
(production). Set ``HMI_DEBUG=1`` to use the Flask development server instead.

Environment variables (all optional):

- ``HMI_SESSION_SECRET``  session signing key; otherwise one is generated
  once and kept in ``backend/instance/session_secret``
- ``HMI_CORS_ORIGINS``    comma-separated origins allowed to call the API
  from another host (the HMI itself is same-origin and needs none)
- ``HMI_HOST`` / ``HMI_PORT``  listen address (default 0.0.0.0:8001)
- ``HMI_CONFIG``          config directory or legacy JSON file
"""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from flask import Flask
from flask_cors import CORS

from admin_api import admin_api, uses_default_password
from collector_admin_api import (
    collector_admin_api, initialize_collector_auto_start, initialize_delivery_auto_start,
    initialize_fuel_schedule,
)
from database_api import database_api
from modbus_api import modbus_api, poller
from sqlite_admin_api import sqlite_admin_api

INSTANCE_DIR = Path(__file__).resolve().parent / "instance"


def session_secret() -> str:
    configured = os.environ.get("HMI_SESSION_SECRET")
    if configured:
        return configured
    secret_file = INSTANCE_DIR / "session_secret"
    if not secret_file.is_file():
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
        secret_file.write_text(secrets.token_hex(32), encoding="utf-8")
    return secret_file.read_text(encoding="utf-8").strip()


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=session_secret(),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    origins = [origin.strip() for origin in os.environ.get("HMI_CORS_ORIGINS", "").split(",") if origin.strip()]
    if origins:
        CORS(app, origins=origins, supports_credentials=True)

    # Static routes first; modbus_api owns the generic /api/<page_name> route.
    for blueprint in (database_api, admin_api, sqlite_admin_api, collector_admin_api, modbus_api):
        app.register_blueprint(blueprint)
    return app


app = create_app()


def main() -> None:
    host = os.environ.get("HMI_HOST", "0.0.0.0")
    port = int(os.environ.get("HMI_PORT", "8001"))
    if uses_default_password():
        print("WARNING: the admin password is still the default. "
              "Change it with: python backend/manage.py set-password", flush=True)
    poller.ensure_started()
    initialize_delivery_auto_start()
    initialize_collector_auto_start()
    initialize_fuel_schedule()
    if os.environ.get("HMI_DEBUG") == "1":
        app.run(host=host, port=port, debug=True, use_reloader=False)
        return
    from waitress import serve

    print(f"ORMIN HMI backend listening on http://{host}:{port}", flush=True)
    serve(app, host=host, port=port, threads=8)


if __name__ == "__main__":
    main()
