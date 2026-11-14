import { describe, expect, it } from "vitest";
import {
  barToMpa,
  fromUtcInputValue,
  getLatestTimestampMs,
  mergeTrendPayload,
  shiftUtcInputValue,
  toUtcInputValue,
} from "./trendData";

describe("UTC input helpers", () => {
  it("round-trips datetime-local values in UTC", () => {
    const ms = Date.UTC(2026, 10, 14, 7, 5);
    expect(toUtcInputValue(ms)).toBe("2026-11-14T07:05");
    expect(fromUtcInputValue("2026-11-14T07:05")).toBe(ms);
    expect(toUtcInputValue(null)).toBe("");
    expect(fromUtcInputValue("")).toBeNull();
  });

  it("shifts by whole hours and keeps invalid input", () => {
    expect(shiftUtcInputValue("2026-11-14T07:05", 24)).toBe("2026-11-15T07:05");
    expect(shiftUtcInputValue("", 24)).toBe("");
  });
});

describe("trend records", () => {
  const record = (timestampMs, value, channelDescription = "Engine Power") => ({
    engine: 1,
    channelDescription,
    timestampMs,
    value,
  });

  it("finds the latest timestamp", () => {
    expect(getLatestTimestampMs([record(5, 1), record(9, 1), record(2, 1)])).toBe(9);
    expect(getLatestTimestampMs(undefined)).toBe(0);
  });

  it("merges live updates without duplicates and keeps the start of range", () => {
    const current = { records: [record(1, 10), record(2, 20)], meta: { rangeStartMs: 1, rangeEndMs: 2 } };
    const next = { records: [record(2, 21), record(3, 30)], meta: { rangeStartMs: 2, rangeEndMs: 3 } };
    const merged = mergeTrendPayload(current, next);
    expect(merged.records.map((item) => [item.timestampMs, item.value])).toEqual([
      [1, 10],
      [2, 21],
      [3, 30],
    ]);
    expect(merged.meta).toMatchObject({ rangeStartMs: 1, rangeEndMs: 3 });
    expect(mergeTrendPayload(null, next)).toBe(next);
  });

  it("converts bar to MPa only when the unit is bar", () => {
    expect(barToMpa(25, " Bar ")).toBe(2.5);
    expect(barToMpa(2.5, "MPa")).toBe(2.5);
  });
});
