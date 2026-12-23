import { describe, expect, it } from "vitest";
import { serviceRows } from "./serviceHealth";

const time = "2026-12-23T01:20:00Z";
const started = "2026-12-23T01:10:00Z";
const statuses = ({ collector, fuel, sender } = {}) => serviceRows({
  time, backend_pid: 5,
  collector: { running: true, started_at: started, interval: 30, last_commit: time, ...collector },
  fuel: { running: false, next_run: time, ...fuel },
  sender: { running: true, enabled: true, ...sender },
}).map((row) => row[1]);

describe("Admin service status", () => {
  it("distinguishes successful writes from scheduled calculations", () => {
    expect(statuses()).toEqual(["Running", "Running", "Writing", "Scheduled", "Running"]);
  });
  it("does not report old or missing writes as healthy", () => {
    expect(statuses({ collector: { last_commit: started } })[2]).toBe("Delayed");
    expect(statuses({ collector: { last_commit: null } })[2]).toBe("Unverified");
    expect(statuses({ collector: { last_commit: "2026-12-23T00:01:00Z" } })[2]).toBe("Unverified");
  });
  it("distinguishes a failed read and retries from stopped services", () => {
    expect(statuses({ collector: { connected: false, last_event: time }, sender: { retrying: true },
      fuel: { last_exit_code: 1 } })).toEqual(["Running", "Retrying", "Blocked", "Failed", "Retrying"]);
    expect(statuses({ collector: { running: false }, fuel: { running: true },
      sender: { enabled: false, running: false } })).toEqual(["Running", "Stopped", "Stopped", "Running", "Disabled"]);
  });
});
