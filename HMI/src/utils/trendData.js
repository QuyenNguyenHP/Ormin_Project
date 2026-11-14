/** Pure helpers for history/trend screens (no React, easy to test). */

const pad = (value) => String(value).padStart(2, "0");

/** Timestamp (ms) -> "YYYY-MM-DDTHH:mm" in UTC for <input type="datetime-local">. */
export const toUtcInputValue = (timestampMs) => {
  if (!timestampMs) {
    return "";
  }
  const date = new Date(timestampMs);
  return `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}T${pad(
    date.getUTCHours()
  )}:${pad(date.getUTCMinutes())}`;
};

/** "YYYY-MM-DDTHH:mm" read as UTC -> timestamp (ms), or null when empty. */
export const fromUtcInputValue = (inputValue) => (inputValue ? new Date(`${inputValue}:00Z`).getTime() : null);

export const shiftUtcInputValue = (inputValue, deltaHours) => {
  const timestampMs = fromUtcInputValue(inputValue);
  return timestampMs ? toUtcInputValue(timestampMs + deltaHours * 3600000) : inputValue;
};

export const getLatestTimestampMs = (records) =>
  (Array.isArray(records) ? records : []).reduce(
    (latest, record) => Math.max(latest, Number(record?.timestampMs ?? 0)),
    0
  );

/** Merge two record lists, de-duplicated by engine + channel + timestamp, sorted by time. */
export const mergeTrendRecords = (currentRecords, nextRecords) => {
  const byKey = new Map();
  [...(Array.isArray(currentRecords) ? currentRecords : []), ...(Array.isArray(nextRecords) ? nextRecords : [])].forEach(
    (record) => {
      const key = `${Number(record?.engine ?? 0)}|${String(record?.channelDescription ?? "")}|${Number(
        record?.timestampMs ?? 0
      )}`;
      byKey.set(key, record);
    }
  );
  return Array.from(byKey.values()).sort(
    (left, right) => Number(left?.timestampMs ?? 0) - Number(right?.timestampMs ?? 0)
  );
};

/** Append a live update to the loaded payload, keeping the original start of range. */
export const mergeTrendPayload = (currentPayload, nextPayload) => {
  if (!currentPayload) return nextPayload;
  if (!nextPayload) return currentPayload;
  return {
    ...currentPayload,
    ...nextPayload,
    records: mergeTrendRecords(currentPayload.records, nextPayload.records),
    meta: {
      ...currentPayload.meta,
      ...nextPayload.meta,
      rangeStartMs: currentPayload?.meta?.rangeStartMs ?? nextPayload?.meta?.rangeStartMs ?? null,
      rangeEndMs: nextPayload?.meta?.rangeEndMs ?? currentPayload?.meta?.rangeEndMs ?? null,
    },
  };
};

/** Convert bar to MPa when the stored unit is bar (pressure trend). */
export const barToMpa = (value, unit) => {
  const numericValue = Number(value ?? 0);
  return String(unit ?? "").trim().toLowerCase() === "bar" ? numericValue / 10 : numericValue;
};
