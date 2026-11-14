"""History endpoints (consumption, trends, daily fuel) served from SQLite.

Every history screen reads the same long-format table
(Engine, Channel Description, Timestamp, Value, Unit). Each screen only
differs by its config section in ``settings.json``:

- ``fo_consumption`` / ``ho_consumption``   ->  /api/do-consumption, /api/ho-consumption
- ``pressure_trend_history``                ->  /api/pressure_trend
- ``exh_temp_trend_history``                ->  /api/exh_temp_trend
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from flask import Blueprint, jsonify, request

import config_store

database_api = Blueprint("database_api", __name__)

DEFAULT_DATABASE = "database/database"
MIN_VISIBLE_ENGINE_NUMBER = 1
CONSUMPTION_SECTIONS = {"do-consumption": ("fo_consumption", "D.O."), "ho-consumption": ("ho_consumption", "H.O.")}
TREND_SECTIONS = {"pressure_trend": ("pressure_trend_history", "Pressure trend"), "exh_temp_trend": ("exh_temp_trend_history", "Exhaust temperature trend")}


def quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def shared_database_path() -> Path:
    return config_store.resolve_path(config_store.snapshot().get("database_path", DEFAULT_DATABASE))


def section_database_path(section: dict[str, Any]) -> Path:
    shared = shared_database_path()
    if not section.get("database_path"):
        return shared
    path = config_store.resolve_path(section["database_path"])
    return path if path.is_file() or not shared.is_file() else shared


def database_paths() -> list[tuple[str, Path]]:
    """(usage, path) of every database the history screens use, for the admin page."""
    config = config_store.snapshot()
    usages = [("Shared history", shared_database_path())]
    for key, label in (*CONSUMPTION_SECTIONS.values(), *TREND_SECTIONS.values()):
        usages.append((label if "trend" in label.lower() else f"{label} consumption", section_database_path(config.get(key, {}))))
    usages.append(("Modbus collector", shared_database_path()))
    return usages


@dataclass(frozen=True)
class HistoryTable:
    """Where one screen's history lives, with every identifier already quoted."""

    path: Path
    table: str
    timestamp: str
    engine: str
    channel: str
    value: str
    unit: str

    @classmethod
    def from_section(cls, section: dict[str, Any]) -> "HistoryTable":
        def column(name: str, default: str) -> str:
            return quote_identifier(str(section.get(name, default)))

        return cls(
            path=section_database_path(section),
            table=column("table_name", "database"),
            timestamp=column("timestamp_column", "Timestamp"),
            engine=column("engine_column", "Engine"),
            channel=column("channel_description_column", "Channel Description"),
            value=column("value_column", "Value"),
            unit=column("unit_column", "Unit"),
        )

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def select_records(
        self,
        connection: sqlite3.Connection,
        *,
        engines: list[int],
        channels: list[str],
        default_unit: str,
        window_minutes: int,
        start_time: str | None,
        end_time: str | None,
        order_by: str,
    ) -> list[sqlite3.Row]:
        """Rows for the engines/channels in an absolute range or the last N minutes."""
        ts = self.timestamp
        if start_time and end_time:
            time_filter = f"{ts} BETWEEN MIN(datetime(?, 'utc'), datetime(?, 'utc')) AND MAX(datetime(?, 'utc'), datetime(?, 'utc'))"
            time_params: tuple = (start_time, end_time, start_time, end_time)
        else:
            latest = f"(SELECT MAX({ts}) FROM {self.table})"
            time_filter = f"{ts} BETWEEN datetime({latest}, ?) AND {latest}"
            time_params = (f"-{window_minutes} minutes",)
        engine_marks = ", ".join("?" * len(engines))
        channel_marks = ", ".join("?" * len(channels))
        sql = f"""
            SELECT
                {self.engine} AS engine,
                {self.channel} AS channelDescription,
                CAST(unixepoch({ts}) * 1000 AS INTEGER) AS timestampMs,
                substr(strftime('%Y', {ts}), 3, 2) || strftime('-%m.%d %H-%M-%S', {ts}) AS timestampLabel,
                {self.value} AS value,
                COALESCE({self.unit}, ?) AS unit
            FROM {self.table}
            WHERE {self.engine} IN ({engine_marks})
              AND {self.channel} IN ({channel_marks})
              AND {time_filter}
            ORDER BY {order_by}
        """
        return connection.execute(sql, (default_unit, *engines, *channels, *time_params)).fetchall()

    def time_range(self, connection: sqlite3.Connection, window_minutes: int, start_time: str | None, end_time: str | None) -> sqlite3.Row:
        if start_time and end_time:
            return connection.execute(
                """
                SELECT
                    CAST(unixepoch(MIN(datetime(?, 'utc'), datetime(?, 'utc'))) * 1000 AS INTEGER) AS rangeStartMs,
                    CAST(unixepoch(MAX(datetime(?, 'utc'), datetime(?, 'utc'))) * 1000 AS INTEGER) AS rangeEndMs
                """,
                (start_time, end_time, start_time, end_time),
            ).fetchone()
        return connection.execute(
            f"""
            SELECT
                CAST(unixepoch(MAX({self.timestamp}), ?) * 1000 AS INTEGER) AS rangeStartMs,
                CAST(unixepoch(MAX({self.timestamp})) * 1000 AS INTEGER) AS rangeEndMs
            FROM {self.table}
            """,
            (f"-{window_minutes} minutes",),
        ).fetchone()


def default_window_minutes() -> int:
    return int(config_store.snapshot().get("fo_consumption", {}).get("default_window_minutes", 1440))


def validate_range_arguments(start_time: str | None, end_time: str | None) -> None:
    if bool(start_time) != bool(end_time):
        raise ValueError("Both startTime and endTime are required when using an absolute range.")


def is_visible_engine_number(engine_value: Any) -> bool:
    try:
        return int(engine_value) >= MIN_VISIBLE_ENGINE_NUMBER
    except (TypeError, ValueError):
        return False


# --------------------------------------------------------------------------
# Consumption (flow in/out + engine power per display engine)
# --------------------------------------------------------------------------
def display_engine_configs(section: dict[str, Any]) -> list[dict[str, Any]]:
    source_default = int(section.get("source_engine_index", 0))
    power_default = section.get("engine_power_channel_description_value", "Engine Power")
    engines = section.get("display_engines", [])
    if not engines:
        return [
            {
                "displayEngine": number, "sourceEngine": number, "powerSourceEngine": number,
                "inletChannelDescription": "", "outletChannelDescription": "",
                "powerChannelDescription": power_default, "powerDisplayLabel": "Engine Load",
            }
            for number in range(1, int(section.get("default_end_engine_count", 4)) + 1)
        ]
    return [
        {
            "displayEngine": int(engine["display_engine"]),
            "sourceEngine": int(engine.get("source_engine", source_default)),
            "powerSourceEngine": int(engine.get("power_source_engine", engine.get("source_engine", source_default))),
            "inletChannelDescription": str(engine.get("inlet_channel_description", "")),
            "outletChannelDescription": str(engine.get("outlet_channel_description", "")),
            "powerChannelDescription": str(engine.get("power_channel_description", power_default)),
            "powerDisplayLabel": str(engine.get("power_display_label", "Engine Load")),
        }
        for engine in engines
        if engine.get("display_engine") is not None
    ]


def assign_display_engines(records: list[sqlite3.Row], engines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map each source row to every display engine that uses it."""
    result = []
    for row in records:
        row_dict = dict(row)
        engine_number = int(row_dict.get("engine", 0))
        channel = str(row_dict.get("channelDescription", ""))
        for engine in engines:
            is_flow = channel in {engine["inletChannelDescription"], engine["outletChannelDescription"]}
            is_power = channel == engine["powerChannelDescription"]
            if (is_flow and engine_number == engine["sourceEngine"]) or (
                is_power and engine_number == engine["powerSourceEngine"]
            ):
                result.append({**row_dict, "engine": engine["displayEngine"]})
    return result


def build_consumption_payload(
    page_key: str,
    window_minutes: int | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
) -> dict[str, Any]:
    section_key, label = CONSUMPTION_SECTIONS[page_key]
    section = config_store.snapshot().get(section_key, {})
    table = HistoryTable.from_section(section)
    if not table.path.exists():
        raise FileNotFoundError(f"{label} consumption database not found: {table.path}")
    validate_range_arguments(start_time, end_time)

    engines = display_engine_configs(section)
    power_unit = section.get("engine_power_default_unit", "kW")
    minutes = max(1, int(window_minutes or section.get("default_window_minutes", 1440)))
    source_engines = sorted({e["sourceEngine"] for e in engines} | {e["powerSourceEngine"] for e in engines})
    channels = sorted({
        name for e in engines
        for name in (e["inletChannelDescription"], e["outletChannelDescription"], e["powerChannelDescription"])
        if name
    })
    with table.connect() as connection:
        range_row = table.time_range(connection, minutes, start_time, end_time)
        records = table.select_records(
            connection, engines=source_engines, channels=channels, default_unit=power_unit,
            window_minutes=minutes, start_time=start_time, end_time=end_time,
            order_by=f"{table.engine}, {table.timestamp}",
        )
    return {
        "page": page_key,
        "records": assign_display_engines(records, engines),
        "engines": [e["displayEngine"] for e in engines],
        "meta": {
            "rangeStartMs": range_row["rangeStartMs"],
            "rangeEndMs": range_row["rangeEndMs"],
            "powerChannelDescription": section.get("engine_power_channel_description_value", "Engine Power"),
            "powerUnit": power_unit,
            "displayEngines": engines,
        },
    }


# --------------------------------------------------------------------------
# Trends (several channels for one engine)
# --------------------------------------------------------------------------
def build_trend_payload(
    page_key: str,
    engine_number: int | None = None,
    window_minutes: int | None = None,
    start_time: str | None = None,
    end_time: str | None = None,
    channel_descriptions: list[str] | None = None,
) -> dict[str, Any]:
    section_key, label = TREND_SECTIONS[page_key]
    section = config_store.snapshot().get(section_key, {})
    table = HistoryTable.from_section(section)
    if not table.path.exists():
        raise FileNotFoundError(f"{label} database not found: {table.path}")
    validate_range_arguments(start_time, end_time)

    default_channel = section.get("channel_description_value", "Engine Power")
    default_unit = section.get("default_unit", "kW")
    series_label = section.get("series_label", "Power")
    channels = [name for name in (channel_descriptions or []) if name] or [default_channel]
    minutes = max(1, int(window_minutes or default_window_minutes()))

    with table.connect() as connection:
        engines = [
            int(row["engine"])
            for row in connection.execute(
                f"SELECT DISTINCT {table.engine} AS engine FROM {table.table} WHERE {table.engine} >= ? ORDER BY {table.engine}",
                (MIN_VISIBLE_ENGINE_NUMBER,),
            )
        ]
        if not engines:
            return {
                "page": page_key, "engine": engine_number, "engines": [], "records": [],
                "meta": {"rangeStartMs": None, "rangeEndMs": None, "unit": default_unit, "seriesLabel": series_label, "series": []},
            }
        engine = int(engine_number) if is_visible_engine_number(engine_number) else engines[0]
        range_row = table.time_range(connection, minutes, start_time, end_time)
        records = table.select_records(
            connection, engines=[engine], channels=channels, default_unit=default_unit,
            window_minutes=minutes, start_time=start_time, end_time=end_time,
            order_by=f"{table.timestamp}, {table.channel}",
        )

    first_unit = {}
    for record in records:
        first_unit.setdefault(record["channelDescription"], record["unit"])
    series = [{"channelDescription": name, "label": name, "unit": first_unit.get(name, "")} for name in channels]
    return {
        "page": page_key,
        "engine": engine,
        "engines": engines,
        "records": [dict(row) for row in records],
        "meta": {
            "rangeStartMs": range_row["rangeStartMs"],
            "rangeEndMs": range_row["rangeEndMs"],
            "unit": records[0]["unit"] if records else default_unit,
            "seriesLabel": series[0]["label"] if len(series) == 1 else series_label,
            "channelDescription": series[0]["channelDescription"] if len(series) == 1 else None,
            "series": series,
        },
    }


# --------------------------------------------------------------------------
# Daily fuel consumption (table written by data_collector/daily_fuel_consumption.py)
# --------------------------------------------------------------------------
def build_daily_fuel_payload(start_text: str | None, end_text: str | None) -> dict[str, Any]:
    if bool(start_text) != bool(end_text):
        raise ValueError("Both startDay and endDay are required.")
    start_day = date.fromisoformat(start_text) if start_text else None
    end_day = date.fromisoformat(end_text) if end_text else None
    if start_day and start_day > end_day:
        raise ValueError("startDay must be on or before endDay.")
    if start_day and (end_day - start_day).days >= 30:
        raise ValueError("Select at most 30 UTC days.")
    path = shared_database_path()
    if not path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {path}")

    empty = {"records": [], "meta": {"unit": "L"}}
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as connection:
        connection.row_factory = sqlite3.Row
        if connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'fuel_consumption'"
        ).fetchone() is None:
            return empty
        if start_day is None:
            latest = connection.execute('SELECT MAX("Day") FROM "fuel_consumption"').fetchone()[0]
            if latest is None:
                return empty
            end_day = date.fromisoformat(latest)
            start_day = end_day - timedelta(days=29)
        records = connection.execute(
            """
            SELECT "Engine" AS engine, "Day" AS day, "Fuel_type" AS fuelType, "Consumption (L)" AS consumption
            FROM "fuel_consumption"
            WHERE "Day" BETWEEN ? AND ?
            ORDER BY "Day", "Engine", "Fuel_type"
            """,
            (start_day.isoformat(), end_day.isoformat()),
        ).fetchall()
    return {
        "records": [dict(record) for record in records],
        "meta": {"unit": "L", "startDay": start_day.isoformat(), "endDay": end_day.isoformat()},
    }


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------
def json_response(build: Callable[[], dict[str, Any]]) -> Any:
    try:
        return jsonify(build())
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:  # pragma: no cover - runtime error surface
        return jsonify({"error": str(exc)}), 500


def range_args() -> dict[str, Any]:
    return {
        "window_minutes": request.args.get("windowMinutes", type=int),
        "start_time": request.args.get("startTime", type=str),
        "end_time": request.args.get("endTime", type=str),
    }


@database_api.get("/api/fuel-consumption/daily")
def get_daily_fuel_consumption_route() -> Any:
    return json_response(lambda: build_daily_fuel_payload(request.args.get("startDay"), request.args.get("endDay")))


@database_api.get("/api/do-consumption")
@database_api.get("/api/fo-consumption")
def get_do_consumption_route() -> Any:
    return json_response(lambda: build_consumption_payload("do-consumption", **range_args()))


@database_api.get("/api/ho-consumption")
def get_ho_consumption_route() -> Any:
    return json_response(lambda: build_consumption_payload("ho-consumption", **range_args()))


@database_api.get("/api/pressure_trend")
@database_api.get("/api/exh_temp_trend")
def get_trend_route() -> Any:
    page_key = request.path.rsplit("/", 1)[-1]
    return json_response(lambda: build_trend_payload(
        page_key,
        engine_number=request.args.get("engine", type=int),
        channel_descriptions=request.args.getlist("channelDescription"),
        **range_args(),
    ))
