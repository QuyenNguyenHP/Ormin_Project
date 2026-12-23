"""Single place that loads and saves the backend configuration.

The configuration lives in ``backend/config/`` and is split by purpose:

- ``settings.json``  connection, database, history and collector settings
- ``signals.json``   every Modbus signal (address, type, scale, history...)
- ``pages.json``     what each HMI page shows (references signals by id)

Every module reads the merged dictionary through :func:`snapshot` (shared,
read-only, cached until a file changes) or :func:`load` (private copy for
code that will modify and :func:`save` it). A legacy single JSON file is still
accepted: point ``CONFIG_SOURCE`` (or ``HMI_CONFIG``) at it.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Any

from signal_config import resolve_signals

BASE_DIR = Path(__file__).resolve().parent
CONFIG_SOURCE = Path(os.environ.get("HMI_CONFIG", BASE_DIR / "config"))

# Top-level keys stored in their own file; everything else goes to settings.json.
SPLIT_KEYS = ("signals", "pages")
SETTINGS_FILE = "settings.json"
DEFAULT_RETENTION_DAYS = 90

lock = RLock()
_cache: dict[str, Any] = {"key": None, "config": None, "pages": None}


def retention_days(output: dict[str, Any]) -> int:
    """Sensor history policy shared by the collector and admin cleanup."""
    return int(output.get("retention_days", DEFAULT_RETENTION_DAYS))


def _source() -> Path:
    return Path(CONFIG_SOURCE)


def _is_split(source: Path) -> bool:
    """A directory (existing, or a new path without .json) holds the split files."""
    return source.is_dir() or (not source.exists() and source.suffix.lower() != ".json")


def base_dir(source: Path | None = None) -> Path:
    """Directory that relative paths in the config (database, CSV) are resolved from."""
    source = Path(source or _source())
    # backend/config/ -> backend/ ; legacy backend/backend_config.json -> backend/
    if _is_split(source):
        return source.parent if source.name == "config" else source
    return source.parent


def _files(source: Path) -> list[Path]:
    if _is_split(source):
        return [source / SETTINGS_FILE, *(source / f"{key}.json" for key in SPLIT_KEYS)]
    return [source]


def _read(source: Path) -> dict[str, Any]:
    if not _is_split(source):
        with source.open("r", encoding="utf-8") as file:
            return json.load(file)
    with (source / SETTINGS_FILE).open("r", encoding="utf-8") as file:
        config = json.load(file)
    for key in SPLIT_KEYS:
        part = source / f"{key}.json"
        if part.is_file():
            with part.open("r", encoding="utf-8") as file:
                config[key] = json.load(file)
    return config


def _cache_key(source: Path) -> tuple:
    stats = []
    for path in _files(source):
        try:
            stat = path.stat()
            stats.append((str(path), stat.st_mtime_ns, stat.st_size))
        except FileNotFoundError:
            stats.append((str(path), None, None))
    return tuple(stats)


def snapshot(source: Path | None = None) -> dict[str, Any]:
    """Return the shared configuration. Do not modify the result."""
    source = Path(source or _source())
    if source != _source():
        return _read(source)
    with lock:
        key = _cache_key(source)
        if _cache["key"] != key:
            _cache.update(key=key, config=_read(source), pages=None)
        return _cache["config"]


def load(source: Path | None = None) -> dict[str, Any]:
    """Return a private copy that the caller may modify and pass to :func:`save`."""
    return copy.deepcopy(snapshot(source))


def resolved_pages() -> dict[str, Any]:
    """Page configs with every ``{"signal": id}`` reference expanded (cached)."""
    with lock:
        config = snapshot()
        if _cache["pages"] is None or _cache["config"] is not config:
            _cache["pages"] = resolve_signals(config.get("pages", {}), config.get("signals", {}))
        return _cache["pages"]


def format_config(value: Any, depth: int = 0) -> str:
    """Pretty JSON that keeps each signal or signal reference on one line."""
    if isinstance(value, dict) and value:
        if "source_type" in value or (
            "signal" in value and all(not isinstance(item, (dict, list)) for item in value.values())
        ):
            return json.dumps(value, ensure_ascii=False)
        items = [
            f"{json.dumps(key, ensure_ascii=False)}: {format_config(item, depth + 1)}"
            for key, item in value.items()
        ]
        opening, closing = "{", "}"
    elif isinstance(value, list) and value:
        items = [format_config(item, depth + 1) for item in value]
        opening, closing = "[", "]"
    else:
        return json.dumps(value, ensure_ascii=False)
    indent = "  " * (depth + 1)
    return opening + "\n" + indent + (",\n" + indent).join(items) + "\n" + "  " * depth + closing


def _write_atomic(path: Path, value: Any) -> None:
    """Replace the file in one step so readers never see a partial config."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp"
    ) as temporary_file:
        temporary_file.write(format_config(value))
        temporary_file.write("\n")
        temporary_path = Path(temporary_file.name)
    temporary_path.replace(path)


def save(config: dict[str, Any], source: Path | None = None) -> None:
    """Persist the full configuration, writing only the files whose content changed."""
    source = Path(source or _source())
    with lock:
        if not _is_split(source):
            _write_atomic(source, config)
        else:
            current = _read(source) if (source / SETTINGS_FILE).is_file() else {}
            settings = {key: value for key, value in config.items() if key not in SPLIT_KEYS}
            if settings != {key: value for key, value in current.items() if key not in SPLIT_KEYS}:
                _write_atomic(source / SETTINGS_FILE, settings)
            for key in SPLIT_KEYS:
                if key in config and config[key] != current.get(key):
                    _write_atomic(source / f"{key}.json", config[key])
        _cache.update(key=None, config=None, pages=None)


def update(mutator) -> dict[str, Any]:
    """Load, apply ``mutator(config)`` and save under the config lock."""
    with lock:
        config = load()
        mutator(config)
        save(config)
        return config


def resolve_path(raw_path: str | Path, source: Path | None = None) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else (base_dir(source) / path).resolve()
