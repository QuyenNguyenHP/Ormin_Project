"""Durable, ordered delivery of completed history snapshots."""
import argparse
import filecmp
import json
import os
import shlex
import shutil
import tempfile
import re
import subprocess
import time
import sys
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

if __package__:
    from . import stability
else:
    import stability

FILENAME_PREFIX = "modbus_data"
DEFAULTS = {
    "enabled": False,
    "zip_interval_minutes": 3,
    "prefix": FILENAME_PREFIX,
    "recipient": "B72D87847AEEDD0CE21DD9D269823AEA74CFB430",
    "queue_directory": ".",
    "archive_directory": str(Path.home() / "archive"),
    "primary": "opc@129.150.37.135:/input/H429",
    "primary_port": 22,
}


def validate_integer(value, label, maximum):
    digits = str(value)
    if not re.fullmatch(r"[0-9]{1,5}", digits) or not 1 <= int(digits) <= maximum:
        raise ValueError(f"{label} must be a whole number from 1 to {maximum}.")
    return int(digits)


def with_defaults(settings):
    result = {key: settings.get(key, value) for key, value in DEFAULTS.items()}
    result["prefix"] = FILENAME_PREFIX
    return result


def validate(settings):
    if not isinstance(settings, dict) or not isinstance(settings.get("enabled"), bool):
        raise ValueError("Delivery requires an enabled flag.")
    result = with_defaults(settings)
    result["zip_interval_minutes"] = validate_integer(
        result["zip_interval_minutes"], "ZIP interval (minutes)", 1440
    )
    for key in ("queue_directory", "archive_directory"):
        value = result[key]
        if not isinstance(value, str) or not value.strip() or len(value) > 2048 or "\x00" in value:
            raise ValueError(f"Invalid {key}.")
        result[key] = value.strip()
    if not Path(result["archive_directory"]).is_absolute():
        raise ValueError("Use an absolute path for the ASC archive.")
    patterns = {
        "recipient": r"(?:[A-Fa-f0-9]{40}|[\w.+-]+@[\w.-]+)",
        "primary": r"[\w][\w.-]*@[\w][\w.-]*:/[\w./-]*",
    }
    for key, pattern in patterns.items():
        value = result[key]
        if not isinstance(value, str) or len(value) > 512 or not re.fullmatch(pattern, value, re.ASCII):
            raise ValueError(f"Invalid delivery {key}.")
    result["primary_port"] = validate_integer(result["primary_port"], "SCP port", 65535)
    return result


def csv_storage(output):
    legacy_path = Path(output.get("csv_path", "database/modbus_history.csv"))
    return Path(output.get("csv_directory", legacy_path.parent))


def queue_root(csv_directory, settings):
    return csv_directory / settings.get("queue_directory", ".") / ".delivery"


def archive_encrypted(source, directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / source.name
    if target.exists():
        if filecmp.cmp(source, target, shallow=False):
            return target
        raise FileExistsError(f"Different archived file already exists: {target}")
    # Publish only a complete copy, even on a separate archive filesystem.
    with tempfile.NamedTemporaryFile(dir=directory) as temporary:
        with source.open("rb") as stream:
            shutil.copyfileobj(stream, temporary)
        temporary.flush()
        os.fsync(temporary.fileno())
        os.link(temporary.name, target)
    return target


def read_log(root):
    try:
        data = json.loads((root / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    if isinstance(data.get("events"), list):
        return data["events"][-100:]
    return [data] if data.get("message") else []


def report(root, stage, message, state="running"):
    entry = {"stage": stage, "state": state, "message": message,
             "time": datetime.now(timezone.utc).isoformat()}
    try:
        root.mkdir(parents=True, exist_ok=True)
        events = read_log(root)[-99:] + [entry]
        temporary = root / "status.tmp"
        temporary.write_text(json.dumps({**entry, "events": events}), encoding="utf-8")
        temporary.replace(root / "status.json")
    except OSError:
        # Log failures must not interrupt delivery or trigger a duplicate upload.
        print("Unable to update delivery log.", flush=True)


def status(root):
    events = read_log(root)
    return {
        **(events[-1] if events else {}),
        "events": events,
        "snapshots": sum(1 for _ in (root / "inbox").glob("*.csv")),
        "batches": sum(1 for _ in (root / "pending").glob("*")),
    }


def execute(command, stage):
    try:
        subprocess.run(command, check=True, timeout=120, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
    except subprocess.CalledProcessError as exc:
        detail = " ".join((exc.stderr or "").split())[-400:]
        raise RuntimeError(f"{stage} failed (exit {exc.returncode}): {detail}") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"{stage} failed ({exc.__class__.__name__})") from exc


def encrypted_path(batch):
    # Pending uploads from earlier versions may already have a remote acknowledgement.
    legacy = batch / (batch.name + ".zip.asc")
    return legacy if legacy.exists() else batch / (batch.name + ".asc")


def prepare(batch: Path, settings):
    root = batch.parent.parent
    archive = batch / (batch.name + ".zip")
    encrypted = encrypted_path(batch)
    if not archive.exists():
        snapshots = sorted(batch.glob("*.csv"))
        report(root, "ZIP", f"Compressing {len(snapshots)} CSV → {archive.name}")
        temporary = batch / "archive.tmp"
        with ZipFile(temporary, "w", ZIP_DEFLATED) as package:
            for snapshot in snapshots:
                package.write(snapshot, snapshot.name)
        temporary.replace(archive)
        stability.record("sender", zips=1)
        report(root, "ZIP", f"Created {archive.name}", "ok")
    for snapshot in batch.glob("*.csv"):
        snapshot.unlink()
    if not encrypted.exists():
        temporary = batch / "encrypted.tmp"
        command = ["gpg", "--batch", "--yes", "--pinentry-mode", "error",
                 "--trust-model", "always", "--sign", "--encrypt", "--armor",
                 "--recipient", settings["recipient"], "--output", str(temporary),
                 str(archive)]
        report(root, "GPG", shlex.join(command))
        execute(command, "GPG signing/encryption")
        temporary.replace(encrypted)
        stability.record("sender", encrypted=1)
        report(root, "GPG", f"Signed and encrypted {encrypted.name}", "ok")


def deliver(batch: Path, settings):
    root = batch.parent.parent
    encrypted = encrypted_path(batch)
    # Reuse the acknowledgement from batches sent by the two-server collector.
    marker = batch / "primary"
    if not marker.exists():
        target = settings["primary"].rstrip("/") + "/" + encrypted.name
        command = ["scp", "-B", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=15",
                 "-P", str(settings["primary_port"]), str(encrypted), target]
        report(root, "SCP", shlex.join(command))
        try:
            execute(command, "SCP")
        except RuntimeError:
            stability.record("sender", scp_failures=1)
            raise
        marker.touch()
        stability.record("sender", sent_files=1, file=encrypted)
        report(root, "SCP", f"Sent {encrypted.name}", "ok")
    report(root, "ARCHIVE", f"Saving {encrypted.name} to {settings['archive_directory']}")
    archived = archive_encrypted(encrypted, Path(settings["archive_directory"]))
    completed = batch.parent.parent / "archive" / batch.name
    completed.parent.mkdir(exist_ok=True)
    batch.rename(completed)
    stability.record("sender", archived=1)
    (completed / encrypted.name).unlink()
    report(root, "ARCHIVE", f"Saved {archived}", "ok")


def process_queue(root, settings, pack):
    pending = root / "pending"
    pending.mkdir(parents=True, exist_ok=True)
    if pack:
        snapshots = sorted((root / "inbox").glob("*.csv"))
        if snapshots:
            name = snapshots[-1].stem
            if not re.fullmatch(r"modbus_data_[0-9]{8}_[0-9]{6}(?:_[0-9]+)?", name):
                # Older inbox files can have arbitrary configured prefixes.
                name = FILENAME_PREFIX + datetime.now(timezone.utc).strftime("_%Y%m%d_%H%M%S")
            batch = pending / name
            batch.mkdir()
            for snapshot in snapshots:
                snapshot.rename(batch / snapshot.name)
    batches = []
    for batch in sorted(pending.iterdir(), key=lambda path: path.stat().st_mtime):
        if batch.is_dir():
            if not any(batch.iterdir()):
                batch.rmdir()
                continue
            prepare(batch, settings)
            batches.append(batch)
    for batch in batches:
        deliver(batch, settings)


def worker(root, settings):
    stability.record("sender", starts=1)
    interval = settings["zip_interval_minutes"] * 60
    # Resume the current batch interval after a sender restart.
    try:
        oldest = min((p.stat().st_mtime for p in (root / "inbox").glob("*.csv")), default=None)
    except OSError:
        oldest = None
    age = max(0, time.time() - oldest) if oldest is not None else 0
    next_pack = time.monotonic() + max(0, interval - age)
    report(root, "QUEUE", f"Started. ZIP interval: {settings['zip_interval_minutes']} min.", "waiting")
    while True:
        try:
            pack = time.monotonic() >= next_pack
            if pack:
                next_pack = time.monotonic() + interval
            process_queue(root, settings, pack)
        except Exception as exc:
            stability.record("sender", delivery_failures=1)
            message = f"{exc}. Retrying in 60 seconds."
            report(root, "ERROR", message, "error")
            print("Delivery failed. See the Admin delivery log.", flush=True)
        time.sleep(max(0, min(60, next_pack - time.monotonic())))


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import config_store

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=config_store.CONFIG_SOURCE)
    source = parser.parse_args().config.resolve()
    collector = config_store.load(source)["data_collector"]
    settings = collector.get("delivery", {})
    if not settings.get("enabled"):
        return
    directory = config_store.base_dir(source) / csv_storage(collector["output"])
    worker(queue_root(directory, settings), validate(settings))


if __name__ == "__main__":
    main()
