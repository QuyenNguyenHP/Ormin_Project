"""Keep signals.json in step with the PLC data-mapping CSV.

The CSV (columns data_type, address, label, ...) is the reference list of
every point the PLC exposes. A row with a label is a point that can be read.

``sync(config, rows)`` updates the configuration in place:

* every signal gets the CSV label, written in one style (sentence case,
  plant abbreviations kept in capitals, see ``normalize_label``);
* the engine prefix ("D/G#1 ") is dropped for signals that belong to an
  engine, because the screens and the history table already carry the engine;
* labelled CSV rows that no signal reads yet are added as new signals;
* history uses the label as its channel description, so history, screens and
  CSV all use the same name.

It returns a report plus the list of history renames (old engine/channel ->
new engine/channel) that ``migrate_history`` applies to an existing database.
"""
from __future__ import annotations

import csv
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

SOURCE_TYPES = {"discrete inputs": "discrete_input", "holding registers": "holding_register"}

# Written exactly like this wherever they appear (matched case-insensitively,
# ignoring dots, so "L.O." and "lo" both become "LO").
ABBREVIATIONS = [
    "D/G", "T/C", "DO/HO", "DO", "HO", "FO", "LO", "CW", "JW", "HT", "LT",
    "VCB", "OMD", "FWD", "MPa", "U", "V", "W",
    "H", "L",  # "(H)" / "(L)": high and low word of a 32-bit value
]
_ABBREVIATION_KEYS = {re.sub(r"[.\s]", "", item).lower(): item for item in ABBREVIATIONS}

# Spelling fixes applied before the casing rules.
SPELLING = [
    (r"\bbeaing\b", "bearing"),
    (r"\banit-", "anti-"),
    (r"\bpress\.?\s*switch\b", "pressure switch"),
    (r"\bpress\b\.?", "pressure"),
    (r"\btemp\.", "temp"),
    (r"\bturbo-charger\b", "turbocharger"),
    (r"\bNo\.\s*(\d+)\s*", r"No.\1 "),
    (r"\s*-\s*", " - "),
    (r"(\w)\(", r"\1 ("),
    (r"\s+", " "),
]
# "Fly-wheel" etc. keep their hyphen; the generic " - " rule above would split them.
HYPHENATED = ["anti-fly-wheel", "fly-wheel", "non-close", "make-up"]

# Corrections for rows where the CSV label is wrong, keyed by (source_type, address).
CSV_CORRECTIONS: dict[tuple[str, int], str] = {
    ("discrete_input", 11660): "No.1 DO Feed Pump - Auto mode",
    ("discrete_input", 11661): "No.2 DO Feed Pump - Auto start",
    ("discrete_input", 11665): "No.2 DO Feed Pump - Auto mode",
    ("discrete_input", 11673): "No.2 HO Transfer Pump - Abnormal trip",
    ("discrete_input", 11675): "No.2 HO Transfer Pump - Auto mode",
    ("holding_register", 40061): "D/G#1 HO Engine Return Flow (H)",
}

ENGINE_COUNT = 4
DI_ENGINE_BLOCK = (10001, 400)   # engine n uses 10001 + 400*(n-1) ... +399
HR_ENGINE_BLOCK = (40001, 100)   # engine n uses 40001 + 100*(n-1) ... +99


# --------------------------------------------------------------------------
# CSV
# --------------------------------------------------------------------------
def read_csv(path: Path | str) -> list[dict[str, Any]]:
    """Labelled rows as {source_type, address, label}, with known CSV mistakes corrected."""
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            label = (row.get("label") or "").strip()
            source_type = SOURCE_TYPES.get((row.get("data_type") or "").strip().lower())
            if not label or not source_type:
                continue
            address = int(row["address"])
            label = CSV_CORRECTIONS.get((source_type, address), label)
            engine = engine_of_address(source_type, address)
            if engine:  # the CSV sometimes repeats "D/G#1" in the other engines' blocks
                label = re.sub(r"^D/G\s*#\s*\d+", f"D/G#{engine}", label)
            rows.append({"source_type": source_type, "address": address, "label": label})
    return rows


def engine_of_address(source_type: str, address: int) -> int:
    """Engine number owning this address (0 = shared plant equipment)."""
    start, size = DI_ENGINE_BLOCK if source_type == "discrete_input" else HR_ENGINE_BLOCK
    index = (address - start) // size
    return index + 1 if 0 <= index < ENGINE_COUNT else 0


# --------------------------------------------------------------------------
# Label style
# --------------------------------------------------------------------------
def _word(word: str, first: bool) -> str:
    core = word.strip("()[],:")
    key = re.sub(r"[.\s]", "", core).lower()
    if key in _ABBREVIATION_KEYS:
        return word.replace(core, _ABBREVIATION_KEYS[key])
    if re.search(r"\d|#", core) or core.lower().startswith("no."):
        return word[:1].upper() + word[1:] if core.lower().startswith("no.") else word
    if "/" in core:  # e.g. "DO/HO"
        return "/".join(_word(part, False) for part in word.split("/"))
    lowered = word.lower()
    return lowered[:1].upper() + lowered[1:] if first else lowered


def normalize_label(label: str) -> str:
    """'D/G#1 L.O press.switch for engine(1st)' -> 'D/G#1 LO pressure switch for engine (1st)'."""
    text = label.strip()
    if text.startswith("(") and text.endswith(")") and text.count("(") == 1:
        text = text[1:-1]
    for pattern, replacement in SPELLING:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    for word in HYPHENATED:
        text = re.sub(word.replace("-", r"\s-\s"), word, text, flags=re.IGNORECASE)
    words = text.strip().split(" ")
    result = " ".join(_word(word, index == 0) for index, word in enumerate(words) if word)
    return result[:1].upper() + result[1:]


def strip_engine_prefix(label: str, engine: int) -> str:
    text = re.sub(rf"^D/G\s*#\s*{engine}\s+", "", label)
    return text[:1].upper() + text[1:]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


# --------------------------------------------------------------------------
# Sync
# --------------------------------------------------------------------------
def signal_engine(signal_id: str) -> int:
    """Same rule the collector uses for the history Engine column."""
    match = re.search(r"(?:^|\.)engine_(\d+)(?:[._]|$)", signal_id)
    return int(match[1]) if match else 0


def history_points(signals: dict[str, Any]) -> dict[tuple[str, int], tuple[int, str]]:
    """(signal_id, alias index) -> (engine, channel) as the collector records it."""
    points = {}
    for signal_id, signal in signals.items():
        history = signal.get("history", {})
        if not history.get("enabled", True):
            continue
        engine = signal_engine(signal_id)
        main = (int(history.get("engine", engine)), str(history.get("channel_description") or signal.get("label") or signal_id))
        points[(signal_id, -1)] = main
        for index, alias in enumerate(history.get("aliases", [])):
            if alias.get("enabled", True):
                points[(signal_id, index)] = (
                    int(alias.get("engine", main[0])),
                    str(alias.get("channel_description", main[1])),
                )
    return points


def _csv_label(row: dict[str, Any], signal_id: str | None = None) -> str:
    label = normalize_label(row["label"])
    if row["source_type"] == "holding_register":
        label = re.sub(r"\s*\((H|L)\)$", "", label, flags=re.IGNORECASE)
    engine = signal_engine(signal_id) if signal_id else engine_of_address(row["source_type"], row["address"])
    return strip_engine_prefix(label, engine) if engine else label


def _new_signal_id(row: dict[str, Any], label: str, existing: set[str]) -> str:
    engine = engine_of_address(row["source_type"], row["address"])
    if row["source_type"] == "holding_register" and not engine:
        base = f"plant.{slug(label)}"
    elif engine and label.lower().startswith(f"no.{engine} "):
        base = f"devices.engine_{engine}_{slug(label[len(f'No.{engine} '):])}"
    elif engine:
        base = f"engine_{engine}.{slug(label)}"
    else:
        base = f"devices.{slug(label)}"
    signal_id, counter = base, 2
    while signal_id in existing:
        signal_id, counter = f"{base}_{counter}", counter + 1
    return signal_id


def _unique_labels(signals: dict[str, Any], changed: Iterable[str]) -> list[str]:
    """Number labels that would share one history channel: 'X' -> 'X (1)', 'X (2)'."""
    groups: dict[tuple[int, str], list[str]] = defaultdict(list)
    for signal_id, signal in signals.items():
        if signal.get("history", {}).get("enabled", True):
            groups[(signal_engine(signal_id), signal["label"])].append(signal_id)
    changed = set(changed)
    numbered = []
    for (_, label), ids in groups.items():
        if len(ids) < 2 or not changed.intersection(ids):
            continue
        for index, signal_id in enumerate(sorted(ids, key=lambda item: signals[item]["address"]), start=1):
            signals[signal_id]["label"] = f"{label} ({index})"
            numbered.append(signal_id)
    return numbered


def sync(config: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    signals: dict[str, Any] = config.setdefault("signals", {})
    pages = config.get("pages", {})
    old_points = history_points(signals)

    by_address = {(row["source_type"], row["address"]): row for row in rows}
    covered: set[tuple[str, int]] = set()
    relabelled, unlabelled, added = [], [], []

    for signal_id, signal in signals.items():
        key = (signal["source_type"], int(signal["address"]))
        count = int(signal.get("register_count", 1))
        covered.update((key[0], key[1] + offset) for offset in range(count))
        row = by_address.get(key)
        if row is None:
            unlabelled.append(signal_id)
            label = normalize_label(signal.get("label") or signal_id)
        else:
            label = _csv_label(row, signal_id)
        if signal.get("label") != label:
            relabelled.append((signal_id, signal.get("label"), label))
            signal["label"] = label

    # Two signals on one address record the same value: keep history for the first only.
    first_by_address: dict[tuple[str, int], str] = {}
    for signal_id in sorted(signals):
        key = (signals[signal_id]["source_type"], int(signals[signal_id]["address"]))
        if key in first_by_address:
            signals[signal_id]["history"] = {"enabled": False}
        else:
            first_by_address[key] = signal_id

    existing = set(signals)
    for row in rows:
        key = (row["source_type"], row["address"])
        if key in covered:
            continue
        label = _csv_label(row)
        signal_id = _new_signal_id(row, label, existing)
        existing.add(signal_id)
        signal = {"label": label, "source_type": row["source_type"], "address": row["address"]}
        if row["source_type"] == "discrete_input":
            signal["unit"] = "state"
        else:
            signal.update({"scale": 1, "unit": "-"})  # scale/unit not in the CSV: set them when known
        signals[signal_id] = signal
        added.append(signal_id)

    numbered = _unique_labels(signals, [item[0] for item in relabelled] + added)
    for signal_id, signal in signals.items():  # a duplicate on one address shows the same label
        first = first_by_address.get((signal["source_type"], int(signal["address"])))
        if first and first != signal_id:
            signal["label"] = signals[first]["label"]

    # History: the channel is the label. Legacy aliases are folded into the main channel.
    for signal in signals.values():
        history = signal.get("history")
        if history is None:
            continue
        history.pop("channel_description", None)
        history.pop("aliases", None)
        if history.get("enabled", True):
            history.pop("enabled", None)
        if not history:
            signal.pop("history")

    sync_page_labels(pages, signals)
    config["signals"] = dict(sorted(signals.items()))
    new_points = history_points(config["signals"])

    renames = []
    for key, old in old_points.items():
        new = new_points.get((key[0], -1))
        if new and new != old:
            renames.append({"from": {"engine": old[0], "channel": old[1]}, "to": {"engine": new[0], "channel": new[1]}})
    return {
        "settings": update_settings(config, renames),
        "relabelled": relabelled,
        "added": added,
        "numbered": numbered,
        "unlabelled": unlabelled,
        "renames": renames,
    }


# Pages whose "label" is an element id in an SVG drawing, not display text.
SVG_ID_PAGES = {"pid"}


def sync_page_labels(pages: dict[str, Any], signals: dict[str, Any]) -> None:
    """Page entries show the signal label, so drop page copies of it (P&ID labels are SVG ids)."""

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "signal" in node:
                node.pop("label", None)
                return
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for page_name, page in pages.items():
        if page_name not in SVG_ID_PAGES:
            walk(page)


def update_settings(config: dict[str, Any], renames: list[dict[str, Any]]) -> list[str]:
    """Point consumption / trend settings at the renamed history channels."""
    by_key = {(item["from"]["engine"], item["from"]["channel"]): item["to"] for item in renames}
    by_name: dict[str, set[str]] = defaultdict(set)
    for item in renames:
        by_name[item["from"]["channel"]].add(item["to"]["channel"])
    by_name_unique = {old: next(iter(new)) for old, new in by_name.items() if len(new) == 1}
    changes = []

    for section_name, section in config.items():
        if not isinstance(section, dict):
            continue
        for key in ("engine_power_channel_description_value", "channel_description_value", "series_label"):
            if section.get(key) in by_name_unique:
                changes.append(f"{section_name}.{key}: {section[key]} -> {by_name_unique[section[key]]}")
                section[key] = by_name_unique[section[key]]
        for engine in section.get("display_engines", []):
            source = int(engine.get("source_engine", section.get("source_engine_index", 0)))
            for key in ("inlet_channel_description", "outlet_channel_description"):
                target = by_key.get((source, engine.get(key)))
                if target:
                    changes.append(f"{section_name}.engine {engine.get('display_engine')}.{key}: {engine[key]} -> {target['channel']}")
                    engine[key] = target["channel"]
                    engine["source_engine"] = target["engine"]
            power_source = int(engine.get("power_source_engine", source))
            target = by_key.get((power_source, engine.get("power_channel_description")))
            if target:
                engine["power_channel_description"] = target["channel"]
    return changes


def merge_renames(previous: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Chain renames from earlier syncs so an old database still reaches the newest names."""
    latest = {(item["from"]["engine"], item["from"]["channel"]): item["to"] for item in new}
    merged = []
    for item in previous:
        target = item["to"]
        target = latest.get((target["engine"], target["channel"]), target)
        merged.append({"from": item["from"], "to": target})
    known = {(item["from"]["engine"], item["from"]["channel"]) for item in merged}
    merged.extend(item for item in new if (item["from"]["engine"], item["from"]["channel"]) not in known)
    return [item for item in merged if item["from"] != item["to"]]


# --------------------------------------------------------------------------
# History database
# --------------------------------------------------------------------------
def migrate_history(database: Path | str, table: str, renames: list[dict[str, Any]], dry_run: bool = False) -> Counter:
    """Rename history rows; rows that already exist under the new name are dropped as duplicates."""
    quoted = '"' + table.replace('"', '""') + '"'
    counts: Counter = Counter()
    connection = sqlite3.connect(database)
    try:
        for item in renames:
            old, new = item["from"], item["to"]
            where = (old["engine"], old["channel"])
            (rows,) = connection.execute(
                f'SELECT COUNT(*) FROM {quoted} WHERE "Engine" = ? AND "Channel Description" = ?', where
            ).fetchone()
            if not rows:
                continue
            counts["matched"] += rows
            if dry_run:
                continue
            cursor = connection.execute(
                f'UPDATE OR IGNORE {quoted} SET "Engine" = ?, "Channel Description" = ? '
                f'WHERE "Engine" = ? AND "Channel Description" = ?',
                (new["engine"], new["channel"], *where),
            )
            counts["renamed"] += cursor.rowcount
            cursor = connection.execute(
                f'DELETE FROM {quoted} WHERE "Engine" = ? AND "Channel Description" = ?', where
            )
            counts["duplicates_removed"] += cursor.rowcount
        if not dry_run:
            connection.commit()
    finally:
        connection.close()
    return counts


def backfill_addresses(database: Path | str, table: str, points: Iterable[tuple[int, str, int]], dry_run: bool = False) -> int:
    """Fill "Address" on history rows written before the column existed."""
    quoted = '"' + table.replace('"', '""') + '"'
    connection = sqlite3.connect(database)
    try:
        columns = {row[1] for row in connection.execute(f"PRAGMA table_info({quoted})")}
        if "Address" not in columns:
            if dry_run:
                where = 'WHERE "Engine" = ? AND "Channel Description" = ?'
                return sum(connection.execute(f"SELECT COUNT(*) FROM {quoted} {where}", (e, c)).fetchone()[0]
                           for e, c, _ in points)
            connection.execute(f'ALTER TABLE {quoted} ADD COLUMN "Address" INTEGER')
        total = 0
        for engine, channel, address in points:
            if dry_run:
                total += connection.execute(
                    f'SELECT COUNT(*) FROM {quoted} WHERE "Engine" = ? AND "Channel Description" = ? AND "Address" IS NULL',
                    (engine, channel),
                ).fetchone()[0]
                continue
            total += connection.execute(
                f'UPDATE {quoted} SET "Address" = ? WHERE "Engine" = ? AND "Channel Description" = ? AND "Address" IS NULL',
                (address, engine, channel),
            ).rowcount
        if not dry_run:
            connection.commit()
        return total
    finally:
        connection.close()


def normalized_csv_text(path: Path | str) -> str:
    """The data-mapping CSV with corrected, consistently written labels (other columns unchanged)."""
    import io

    raw = Path(path).read_bytes()
    newline = "\r\n" if b"\r\n" in raw else "\n"
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    rows = list(reader)
    labels: list[str] = []
    groups: dict[tuple[str, int, str], list[int]] = defaultdict(list)
    for index, row in enumerate(rows):
        label = (row.get("label") or "").strip()
        source_type = SOURCE_TYPES.get((row.get("data_type") or "").strip().lower())
        if label and source_type:
            address = int(row["address"])
            label = CSV_CORRECTIONS.get((source_type, address), label)
            engine = engine_of_address(source_type, address)
            if engine:
                label = re.sub(r"^D/G\s*#\s*\d+", f"D/G#{engine}", label)
            label = normalize_label(label)
            groups[(source_type, engine, label)].append(index)
        labels.append(label)
    for indexes in groups.values():
        if len(indexes) > 1:
            for number, index in enumerate(indexes, start=1):
                labels[index] = f"{labels[index]} ({number})"
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=reader.fieldnames, lineterminator=newline)
    writer.writeheader()
    for row, label in zip(rows, labels):
        writer.writerow({**row, "label": label})
    return buffer.getvalue()
