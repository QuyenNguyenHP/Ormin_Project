"""Five-minute ORMIN health samples. Run once per timer tick, as the service user."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from http.client import HTTPConnection
from datetime import datetime, timezone
from pathlib import Path

# Each worker owns one counter file. The monitor reads atomic snapshots and
# never resets them, so events during a restart or a late tick are retained.
METRICS_DIR = os.environ.get("ORMIN_METRICS_DIR")
COUNTERS = {
    "collector": ("starts", "snapshots", "inserted_rows", "updated_rows", "csv_files",
                  "csv_bytes", "read_failures", "outages", "recoveries", "storage_failures"),
    "sender": ("starts", "zips", "encrypted", "sent_files", "sent_bytes",
               "sent_csv_files", "archived", "scp_failures", "delivery_failures"),
}


def record(worker, *, connected=None, file=None, **increments):
    """Best effort only: telemetry failures must never interrupt a worker."""
    if not METRICS_DIR:
        return
    try:
        path = Path(METRICS_DIR) / (worker + ".json")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        state = json.loads(path.read_text()) if path.exists() else {}
        now = time.time()
        state["last_event"] = now
        if connected is not None:
            if not connected and state.get("connected") is not False:
                state["offline_since"] = now
                increments["outages"] = 1
            if connected and state.get("connected") is False:
                increments["recoveries"] = 1
                elapsed = max(0, now - state.pop("offline_since"))
                state["offline_seconds"] = state.get("offline_seconds", 0) + elapsed
            state["connected"] = connected
        if increments.get("snapshots") or increments.get("sent_files"):
            state["last_success"] = now
        if file is not None:
            if worker == "collector":
                increments["csv_bytes"] = file.stat().st_size
            else:
                from zipfile import ZipFile
                increments["sent_bytes"] = file.stat().st_size
                with ZipFile(file.parent / (file.parent.name + ".zip")) as archive:
                    increments["sent_csv_files"] = len(archive.infolist())
        for key, value in increments.items():
            state[key] = state.get(key, 0) + value
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state))
        temporary.replace(path)
    except Exception as exc:
        print(f"Stability counter {worker}: {type(exc).__name__}", flush=True)


def iso(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec="seconds")


def worker_sample(directory, name, previous, now):
    path = directory / (name + ".json")
    data = json.loads(path.read_text()) if path.exists() else {}
    totals = {key: data.get(key, 0) for key in COUNTERS[name]}
    if name == "collector":
        active = max(0, now - data["offline_since"]) if "offline_since" in data else 0
        totals["offline_seconds"] = round(data.get("offline_seconds", 0) + active, 2)
    before = previous.get(name, {}).get("total", {})
    delta = {key: round(value - before[key], 2) if key in before and value >= before[key] else None
             for key, value in totals.items()}
    result = {"total": totals, "interval": delta}
    for key in ("last_success", "last_event", "offline_since"):
        result[key + "_utc"] = iso(data[key]) if key in data else None
    if name == "collector":
        result["last_modbus_read_ok"] = data.get("connected")
    return result


def command(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=5).strip()


def integer(path):
    try:
        return int(Path(path).read_text())
    except (OSError, ValueError):
        return None


def cpu_ticks():
    values = [int(v) for v in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
    return {"total": sum(values), "idle": values[3] + values[4], "iowait": values[4]}


def cpu_sample(previous):
    before = previous.get("cpu", {}).get("ticks")
    if not before:
        before = cpu_ticks()
        time.sleep(0.25)
    ticks = cpu_ticks()
    total = ticks["total"] - before["total"]
    result = {"ticks": ticks, "load_1_5_15": os.getloadavg(), "cores": os.cpu_count()}
    if total > 0:
        result["busy_pct"] = round(100 * (1 - (ticks["idle"] - before["idle"]) / total), 2)
        result["iowait_pct"] = round(100 * (ticks["iowait"] - before["iowait"]) / total, 2)
    temp = integer("/sys/class/thermal/thermal_zone0/temp")
    result["temperature_c"] = temp / 1000 if temp is not None else None
    result["frequency_khz"] = integer("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
    try:
        flags = int(command("vcgencmd", "get_throttled").split("=")[1], 16)
        result["throttle_mask"] = hex(flags)
        for bit, name in enumerate(("under_voltage", "frequency_capped", "throttled", "soft_temp_limit")):
            result[name] = bool(flags & (1 << bit))
            result[name + "_since_boot"] = bool(flags & (1 << (bit + 16)))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        result["throttle_mask"] = None
    return result


def memory_sample():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, rest = line.split(":")
        values[key] = int(rest.split()[0]) * 1024
    total, available = values["MemTotal"], values["MemAvailable"]
    return {"total_bytes": total, "available_bytes": available,
            "used_pct": round(100 * (total - available) / total, 2),
            "swap_used_bytes": values["SwapTotal"] - values["SwapFree"],
            "swap_total_bytes": values["SwapTotal"]}


def device(path):
    number = path.stat().st_dev
    return f"{os.major(number)}:{os.minor(number)}"


def volume(path):
    usage = shutil.disk_usage(path)
    dev = device(path)
    block = Path("/sys/dev/block") / dev
    uuid = block / "dm/uuid"
    if uuid.is_file():
        luks = uuid.read_text().startswith("CRYPT-LUKS")
    else:
        luks = False if block.exists() else None
    return {"device": dev, "source": command("findmnt", "-n", "-o", "SOURCE", "-T", str(path)),
            "luks": luks,
            "total_bytes": usage.total, "used_bytes": usage.used, "available_bytes": usage.free,
            "used_pct": round(100 * usage.used / (usage.used + usage.free), 2)}


def storage_sample(paths, previous):
    volumes, locations = {}, {}
    for name, path in paths.items():
        if not path.exists():
            locations[name] = {"exists": False, "luks": None}
            continue
        dev = device(path)
        if dev not in volumes:
            volumes[dev] = volume(path)
        locations[name] = {"exists": True, "device": dev, "luks": volumes[dev]["luks"]}
    if "database" not in paths:
        return {"volumes": volumes, "locations": locations}
    db = paths["database"]
    size = db.stat().st_size if db.exists() else None
    old = previous.get("storage", {}).get("database_bytes")
    wal = Path(str(db) + "-wal")
    return {"volumes": volumes, "locations": locations, "database_bytes": size,
            "database_delta_bytes": size - old if old is not None and size is not None else None,
            "wal_bytes": wal.stat().st_size if wal.exists() else 0}


def network_sample(previous):
    interfaces = {}
    for name in ("eth0", "eth1", "wlan0"):
        base = Path("/sys/class/net") / name
        if not base.exists():
            continue
        info = {"state": (base / "operstate").read_text().strip()}
        before = previous.get("network", {}).get(name, {})
        for key in ("rx_bytes", "tx_bytes", "rx_errors", "tx_errors", "rx_dropped", "tx_dropped", "carrier_down_count"):
            value = integer(base / key if key == "carrier_down_count" else base / "statistics" / key)
            info[key] = value
            old = before.get(key)
            info[key + "_delta"] = value - old if value is not None and old is not None and value >= old else None
        if name == "wlan0" and Path("/proc/net/wireless").exists():
            for line in Path("/proc/net/wireless").read_text().splitlines():
                fields = line.split()
                if len(fields) >= 4 and fields[0] == "wlan0:":
                    info["signal_dbm"] = float(fields[3])
        interfaces[name] = info
    return interfaces


def hmi_sample():
    # Check Apache and its backend proxy together. Never copy log contents.
    connection = HTTPConnection("127.0.0.1", 80, timeout=3)
    start = time.monotonic()
    try:
        connection.request("GET", "/api/data-collector/log")
        response = connection.getresponse()
        result = {"http_status": response.status}
        if response.status == 200:
            result["collector_running"] = json.load(response)["collector"]["running"]
        result["latency_ms"] = round((time.monotonic() - start) * 1000, 1)
        return result
    finally:
        connection.close()


def firmware_sample():
    unit = "ormin-hmi-backend.service"
    raw = command("systemctl", "show", unit, "-p", "ActiveState,MainPID,NRestarts,ControlGroup")
    props = dict(line.split("=", 1) for line in raw.splitlines())
    result = {"state": props["ActiveState"], "restarts": int(props["NRestarts"]),
              "backend": None, "collector": None, "sender": None}
    if not props.get("ControlGroup"):
        return result
    group = Path("/sys/fs/cgroup") / props["ControlGroup"].lstrip("/")
    for pid in (group / "cgroup.procs").read_text().split():
        proc = Path("/proc") / pid
        try:
            args = (proc / "cmdline").read_bytes().split(b"\0")
            scripts = {Path(os.fsdecode(arg)).name for arg in args}
            if pid == props["MainPID"]:
                role = "backend"
            elif "modbus_csv_db_collector.py" in scripts:
                role = "collector"
            elif "delivery.py" in scripts:
                role = "sender"
            else:
                continue
            fields = dict(line.split(":", 1) for line in (proc / "status").read_text().splitlines())
            result[role] = {"pid": int(pid), "rss_bytes": int(fields["VmRSS"].split()[0]) * 1024,
                            "threads": int(fields["Threads"])}
        except (OSError, KeyError):
            continue
    return result


def queue_sample(root, now):
    inbox = list((root / "inbox").glob("*.csv"))
    pending = list((root / "pending").glob("*"))
    timestamps = []
    for path in inbox + pending:
        try:
            timestamps.append(path.stat().st_mtime)
        except FileNotFoundError:
            continue  # The sender advanced this batch during sampling.
    oldest = min(timestamps, default=None)
    return {"waiting_csv": len(inbox), "pending_batches": len(pending),
            "oldest_age_s": round(max(0, now - oldest)) if oldest is not None else None}


def last_record(stream):
    # Discard only an interrupted final write; preserve all complete samples.
    end = stream.seek(0, os.SEEK_END)
    if not end:
        return {}
    start = max(0, end - 131072)
    stream.seek(start)
    tail = stream.read()
    complete = tail.rfind(b"\n") + 1
    if complete == 0 and start:
        raise ValueError("No complete sample in log tail")
    if complete != len(tail):
        stream.truncate(start + complete)
    return json.loads(tail[:complete].splitlines()[-1]) if complete else {}


def sample(directory, previous):
    import config_store
    from data_collector import delivery

    now = time.time()
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    same_boot = previous if previous.get("boot_id") == boot else {}
    result = {"schema": 1, "time_utc": iso(now), "epoch_s": now, "hostname": os.uname().nodename,
              "boot_id": boot, "uptime_s": float(Path("/proc/uptime").read_text().split()[0]),
              "interval_s": round(now - previous["epoch_s"], 2) if previous else None, "errors": {}}
    probes = {"cpu": (cpu_sample, same_boot), "memory": (memory_sample,),
              "network": (network_sample, same_boot), "firmware": (firmware_sample,),
              "hmi": (hmi_sample,)}
    for name in COUNTERS:
        probes[name] = (worker_sample, directory, name, previous, now)
    paths = {"root": Path("/"), "monitor": directory}
    try:
        cfg = config_store.snapshot()
        collector = cfg["data_collector"]
        settings = delivery.with_defaults(collector.get("delivery", {}))
        csv = config_store.base_dir() / delivery.csv_storage(collector["output"])
        queue = delivery.queue_root(csv, settings)
        paths.update(database=config_store.resolve_path(cfg["database_path"]), csv=csv,
                     queue=queue, archive=Path(settings["archive_directory"]))
        result["settings"] = {"poll_seconds": collector["modbus"]["poll_interval_seconds"],
                              "delivery_enabled": settings["enabled"],
                              "zip_minutes": settings["zip_interval_minutes"]}
        probes["queue"] = (queue_sample, queue, now)
    except Exception as exc:
        result["errors"]["configuration"] = type(exc).__name__
    probes["storage"] = (storage_sample, paths, previous)
    for key, (func, *args) in probes.items():
        try:
            result[key] = func(*args)
        except Exception as exc:
            result["errors"][key] = type(exc).__name__
    return result


def export_json(path):
    """Stream a standard JSON array from completed records, including during collection."""
    print("[")
    separator = ""
    with path.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                break
            print(separator + json.dumps(json.loads(line), separators=(",", ":")), end="")
            separator = ",\n"
    print("\n]")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, metavar="JSONL",
                        help="Convert an existing monitor log to a JSON array on stdout")
    options = parser.parse_args()
    if options.export:
        export_json(options.export)
        return

    import fcntl
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    directory = Path(METRICS_DIR or Path.home() / ".local/share/ormin-hmi/stability")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (directory / "firmware.jsonl").open("a+b") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        previous = last_record(stream)
        data = sample(directory, previous)
        stream.write(json.dumps(data, separators=(",", ":"), allow_nan=False).encode() + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
        print(data["time_utc"], "errors:", data["errors"])


if __name__ == "__main__":
    main()
