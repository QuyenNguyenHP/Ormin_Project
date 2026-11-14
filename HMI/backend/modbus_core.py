"""Modbus reading and decoding shared by the live API and the history collector.

Addresses use the visible Modbus notation (40001 = first holding register,
10001 = first discrete input). Multi-register values start at the high word.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from pymodbus.client import ModbusTcpClient

HOLDING_REGISTER = "holding_register"
DISCRETE_INPUT = "discrete_input"
FAMILY_START = {HOLDING_REGISTER: 40001, DISCRETE_INPUT: 10001}
MAX_REGISTERS_PER_READ = 125
MAX_BITS_PER_READ = 2000
SIGNAL_FIELDS = frozenset({"source_type", "address", "scale", "data_type", "register_count"})


def _field(mapping: Any, name: str, default: Any = None) -> Any:
    if isinstance(mapping, dict):
        return mapping.get(name, default)
    return getattr(mapping, name, default)


def register_count(mapping: Any) -> int:
    return max(1, int(_field(mapping, "register_count", 1) or 1))


def mapping_addresses(mapping: Any) -> list[int]:
    """Every address one mapping needs (high word first for multi-register values)."""
    address = int(_field(mapping, "address"))
    if _field(mapping, "source_type") == DISCRETE_INPUT:
        return [address]
    return [address + offset for offset in range(register_count(mapping))]


def group_contiguous_addresses(addresses: Iterable[int]) -> list[tuple[int, int]]:
    """[40001, 40002, 40003, 40010] -> [(40001, 40003), (40010, 40010)]"""
    groups: list[tuple[int, int]] = []
    for address in sorted(set(addresses)):
        if groups and address == groups[-1][1] + 1:
            groups[-1] = (groups[-1][0], address)
        else:
            groups.append((address, address))
    return groups


def split_address_group(start: int, end: int, max_count: int) -> list[tuple[int, int]]:
    """Split one contiguous range into chunks the protocol accepts."""
    return [(chunk, min(chunk + max_count - 1, end)) for chunk in range(start, end + 1, max_count)]


@dataclass
class ReadResult:
    """Raw values keyed by visible address, plus the ranges that failed."""

    holding: dict[int, int] = field(default_factory=dict)
    discrete: dict[int, int] = field(default_factory=dict)
    errors: list[tuple[str, int, int, str]] = field(default_factory=list)

    def values_for(self, source_type: str) -> dict[int, int]:
        return self.holding if source_type == HOLDING_REGISTER else self.discrete

    def require(self, mappings: Iterable[Any]) -> None:
        """Raise the original read error when any needed address is missing."""
        for mapping in mappings:
            source_type = _field(mapping, "source_type")
            values = self.values_for(source_type)
            for address in mapping_addresses(mapping):
                if address in values:
                    continue
                for error_type, start, end, message in self.errors:
                    if error_type == source_type and start <= address <= end:
                        raise RuntimeError(message)
                raise RuntimeError(f"No data for {source_type} {address}")


class _SimulatedResponse:
    def __init__(self, registers: list[int] | None = None, bits: list[bool] | None = None) -> None:
        self.registers = registers or []
        self.bits = bits or []

    def isError(self) -> bool:  # noqa: N802 - pymodbus naming
        return False


class SimulatedClient:
    """Stand-in PLC for development (HMI_SIMULATE=1): slowly changing values."""

    connected = True

    def connect(self) -> bool:
        return True

    def close(self) -> None:
        pass

    def read_holding_registers(self, address: int, count: int, slave: int = 0) -> _SimulatedResponse:
        tick = int(time.time() // 2)
        return _SimulatedResponse(registers=[(300 + (address + i) * 37 + tick * 3) % 1000 for i in range(count)])

    def read_discrete_inputs(self, address: int, count: int, slave: int = 0) -> _SimulatedResponse:
        tick = int(time.time() // 10)
        return _SimulatedResponse(bits=[(address + i + tick) % 7 == 0 for i in range(count)])


def simulation_enabled() -> bool:
    return os.environ.get("HMI_SIMULATE") == "1"


def open_client(modbus_config: dict[str, Any]) -> ModbusTcpClient:
    if simulation_enabled():
        return SimulatedClient()  # type: ignore[return-value]
    client = ModbusTcpClient(
        host=str(modbus_config["host"]),
        port=int(modbus_config.get("port", 502)),
        timeout=float(modbus_config.get("timeout_seconds", 3)),
    )
    if not client.connect():
        raise ConnectionError(
            f"Unable to connect to Modbus server {modbus_config['host']}:{modbus_config.get('port', 502)}"
        )
    return client


def read_mappings(
    client: ModbusTcpClient,
    unit_id: int,
    mappings: Iterable[Any],
    strict: bool = True,
) -> ReadResult:
    """Read every address the mappings need in as few requests as possible.

    With ``strict`` a failed range raises immediately; otherwise it is recorded
    in ``ReadResult.errors`` so other ranges can still be used.
    """
    mappings = list(mappings)
    result = ReadResult()
    for source_type, max_count in ((HOLDING_REGISTER, MAX_REGISTERS_PER_READ), (DISCRETE_INPUT, MAX_BITS_PER_READ)):
        addresses = [
            address
            for mapping in mappings
            if _field(mapping, "source_type") == source_type
            for address in mapping_addresses(mapping)
        ]
        label = "holding registers" if source_type == HOLDING_REGISTER else "discrete inputs"
        for group_start, group_end in group_contiguous_addresses(addresses):
            for start, end in split_address_group(group_start, group_end, max_count):
                count = end - start + 1
                offset = start - FAMILY_START[source_type]
                if source_type == HOLDING_REGISTER:
                    response = client.read_holding_registers(address=offset, count=count, slave=unit_id)
                else:
                    response = client.read_discrete_inputs(address=offset, count=count, slave=unit_id)
                if response.isError():
                    message = f"Failed to read {label} {start}-{end}"
                    if strict:
                        raise RuntimeError(message)
                    result.errors.append((source_type, start, end, message))
                    continue
                values = response.registers if source_type == HOLDING_REGISTER else response.bits[:count]
                target = result.values_for(source_type)
                for index, value in enumerate(values):
                    target[start + index] = int(value) if source_type == HOLDING_REGISTER else (1 if value else 0)
    return result


def raw_value(mapping: Any, data: ReadResult) -> int:
    """Combine the raw words/bit of one mapping into an integer."""
    source_type = _field(mapping, "source_type")
    address = int(_field(mapping, "address"))
    if source_type == DISCRETE_INPUT:
        return data.discrete[address]
    if source_type != HOLDING_REGISTER:
        raise ValueError(f"Unsupported source_type: {source_type}")
    words = [data.holding[item] for item in mapping_addresses(mapping)]
    count = len(words)
    data_type = str(_field(mapping, "data_type", "uint16") or "uint16").lower()
    if count == 1:
        return words[0]
    if count == 2 and data_type in {"int32", "uint32"}:
        value = (words[0] << 16) | words[1]
        if data_type == "int32" and value >= 0x80000000:
            value -= 0x100000000
        return value
    raise ValueError(
        f"Unsupported holding register mapping: address={address}, "
        f"register_count={count}, data_type={data_type}"
    )


def scale_value(raw: int | float, scale: Any = 1, precision: Any = None) -> int | float:
    value = raw * (1 if scale is None else scale)
    if precision is not None:
        value = round(value, int(precision))
    return int(value) if isinstance(value, float) and value.is_integer() else value


def decode(mapping: Any, data: ReadResult) -> Any:
    """UI value of one mapping: bool for discrete inputs, scaled number otherwise."""
    raw = raw_value(mapping, data)
    if _field(mapping, "source_type") == DISCRETE_INPUT:
        return bool(raw)
    return scale_value(raw, _field(mapping, "scale", 1), _field(mapping, "precision"))


class LivePoller:
    """Background thread that reads all live signals once per poll interval.

    Every HMI screen is served from the latest snapshot, so the PLC sees one
    reader regardless of how many browsers are open.
    """

    def __init__(
        self,
        get_settings: Callable[[], dict[str, Any]],
        get_mappings: Callable[[], list[Any]],
        reader: Callable[[dict[str, Any], list[Any]], ReadResult] | None = None,
    ) -> None:
        self._get_settings = get_settings
        self._get_mappings = get_mappings
        self._reader = reader or self._read
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._client: ModbusTcpClient | None = None
        self._client_key: tuple | None = None
        self._data: ReadResult | None = None
        self._error: str | None = None
        self._updated_at: float | None = None

    # -- lifecycle -----------------------------------------------------
    def ensure_started(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="modbus-poller", daemon=True)
                self._thread.start()

    def refresh(self) -> None:
        """Ask for an immediate poll (e.g. after settings changed)."""
        self._wake.set()

    def _run(self) -> None:
        while True:
            started = time.monotonic()
            self.poll_once()
            interval = max(0.1, float(self._get_settings().get("poll_interval_ms", 2000)) / 1000)
            self._wake.wait(max(0.0, interval - (time.monotonic() - started)))
            self._wake.clear()

    # -- reading -------------------------------------------------------
    def _read(self, settings: dict[str, Any], mappings: list[Any]) -> ReadResult:
        key = (settings["host"], settings.get("port"), settings.get("timeout_seconds"))
        if self._client is None or self._client_key != key or not self._client.connected:
            self._close()
            self._client = open_client(settings)
            self._client_key = key
        return read_mappings(self._client, int(settings.get("unit_id", 1)), mappings, strict=False)

    def _close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None

    def poll_once(self) -> None:
        try:
            data = self._reader(self._get_settings(), self._get_mappings())
            with self._lock:
                self._data, self._error, self._updated_at = data, None, time.time()
        except Exception as exc:  # keep polling whatever the PLC does
            self._close()
            with self._lock:
                self._data, self._error, self._updated_at = None, str(exc), time.time()

    # -- access --------------------------------------------------------
    def latest(self, wait_seconds: float = 0.0) -> tuple[ReadResult | None, str | None, float | None]:
        """Return (data, error, updated_at), waiting briefly for the first poll."""
        self.ensure_started()
        deadline = time.monotonic() + wait_seconds
        while True:
            with self._lock:
                if self._updated_at is not None or time.monotonic() >= deadline:
                    return self._data, self._error, self._updated_at
            time.sleep(0.05)
