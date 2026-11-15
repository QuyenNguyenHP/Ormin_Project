import { describe, expect, it } from "vitest";
import { deviceSummary, filterSections, groupSummary, rowSlots } from "./deviceStatus";

const pump = (run, trip) => ({
  name: "Pump",
  states: [
    { role: "auto", value: 1 },
    { role: "run", value: run },
    { role: "trip", value: trip },
  ],
});

describe("device status helpers", () => {
  it("summarises one device", () => {
    expect(deviceSummary(pump(1, 0))).toEqual({ tripped: false, running: true });
    expect(deviceSummary(pump(0, 1))).toEqual({ tripped: true, running: false });
    expect(deviceSummary({ states: [{ role: "alarm", value: true }] }).tripped).toBe(true);
  });

  it("counts a group across its columns", () => {
    const group = { columns: [[{ devices: [pump(1, 0), pump(0, 1)] }], [{ devices: [pump(1, 1)] }]] };
    expect(groupSummary(group)).toEqual({ tripped: 2, running: 2 });
  });

  it("filters to faults and drops empty sections", () => {
    const sections = [
      { title: "A", devices: [pump(1, 0)] },
      { title: "B", devices: [pump(1, 0), pump(0, 1)] },
    ];
    expect(filterSections(sections, false)).toBe(sections);
    const filtered = filterSections(sections, true);
    expect(filtered.map((section) => section.title)).toEqual(["B"]);
    expect(filtered[0].devices).toHaveLength(1);
  });

  it("lines standard devices up in fixed slots", () => {
    const slots = rowSlots(pump(1, 0));
    expect(slots.map((slot) => slot?.role ?? null)).toEqual(["auto", null, null, "run", "trip"]);
    const motor = { states: [{ role: "run", text: "FWD" }, { role: "run", text: "REV" }] };
    expect(rowSlots(motor)).toBe(motor.states);
  });
});
