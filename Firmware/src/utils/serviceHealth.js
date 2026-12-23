const stamp = (value) => value ? new Date(value).toLocaleString("en-GB", {
  timeZone: "Asia/Singapore", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit",
}) : "—";

const stopped = (worker) => worker.last_exit_code > 0 ? "Failed" : "Stopped";

export function serviceRows({ time, backend_pid, collector, fuel, sender }) {
  const age = (when) => (Date.parse(time) - Date.parse(when)) / 1000;
  const sinceStart = (when) => when && age(when) <= age(collector.started_at) + 1;
  const late = Math.max(collector.interval * 2, 10);
  const offline = sinceStart(collector.last_event) && collector.connected === false;
  let db = "Waiting";
  if (!collector.running) db = "Stopped";
  else if (offline) db = "Blocked";
  else if (sinceStart(collector.last_commit)) db = age(collector.last_commit) > late ? "Delayed" : "Writing";
  else if (age(collector.started_at) > late) db = "Unverified";

  const retention = collector.retention_days;
  const cleanup = retention > 0 ? `Auto-delete after ${retention} days`
    : retention == null ? "Policy unavailable" : "Auto-delete off";
  let transfer = sender.enabled ? stopped(sender) : "Disabled";
  if (sender.running) transfer = sender.retrying ? "Retrying" : "Running";
  const calculation = fuel.running ? "Running" : fuel.last_exit_code > 0 ? "Failed"
    : fuel.next_run ? "Scheduled" : stopped(fuel);
  return [
    ["HMI backend", "Running", backend_pid, "Responding to health checks"],
    ["Modbus collection", collector.running ? (offline ? "Retrying" : "Running") : stopped(collector),
      collector.pid, `Auto-start ${collector.auto_start ? "on" : "off"} · Every ${collector.interval} s${offline ? " · Read failed" : ""}`],
    ["SQLite sensor history", db, collector.pid, `Last commit ${stamp(collector.last_commit)} · ${cleanup}`],
    ["Fuel consumption", calculation, fuel.pid, fuel.running ? `Started ${stamp(fuel.started_at)}`
      : [fuel.finished_at && `Last exit ${fuel.last_exit_code} at ${stamp(fuel.finished_at)}`, fuel.next_run && `Next run ${stamp(fuel.next_run)}`].filter(Boolean).join(" · ") || "No scheduled run"],
    ["Server delivery", transfer, sender.pid, `Delivery ${sender.enabled ? "on" : "off"} · Last transfer ${stamp(sender.last_sent)}`],
  ];
}
