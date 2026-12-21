import { useCallback, useEffect, useState } from "react";
import { Alert, Box, Button, Checkbox, Chip, FormControlLabel, TextField, Typography } from "@mui/material";

const emptyStatus = {
  collector: { running: false, output: [] },
  fuel_calculation: { running: false, output: [] },
};

const formatTimestamp = (value) => value ? new Date(value).toLocaleString() : "—";

function ProcessStatus({ title, process }) {
  const output = process?.output ?? [];
  return (
    <Box sx={{ p: 2.5, border: "1px solid #364153", borderRadius: 2, bgcolor: "#182231", minWidth: 0 }}>
      <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 2, mb: 2 }}>
        <Typography sx={{ color: "#e2e8f0", fontWeight: 600 }}>{title}</Typography>
        <Chip
          size="small"
          label={process?.running ? `Running · PID ${process.pid}` : "Stopped"}
          color={process?.running ? "success" : "default"}
          sx={{ color: process?.running ? undefined : "#cbd5e1", bgcolor: process?.running ? undefined : "#334155" }}
        />
      </Box>
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)" }, gap: 1, mb: 2 }}>
        <Typography sx={{ color: "#94a3b8", fontSize: 13 }}>Started: {formatTimestamp(process?.started_at)}</Typography>
        <Typography sx={{ color: "#94a3b8", fontSize: 13 }}>
          {process?.running ? "Exit code: —" : `Exit code: ${process?.last_exit_code ?? "—"}`}
        </Typography>
      </Box>
      <Box
        component="pre"
        sx={{ m: 0, p: 1.5, minHeight: 82, maxHeight: 230, overflow: "auto", whiteSpace: "pre-wrap", overflowWrap: "anywhere", borderRadius: 1.5, bgcolor: "#0b1220", border: "1px solid #334155", color: "#cbd5e1", fontSize: 12, lineHeight: 1.55 }}
      >
        {output.length ? output.join("\n") : "No process output yet."}
      </Box>
    </Box>
  );
}

function DeliveryLog({ delivery = {}, enabled, sender = {}, busy, runAction }) {
  const running = sender.running;
  const events = delivery.events ?? [];
  const colors = { error: "#fca5a5", ok: "#86efac", running: "#93c5fd" };
  let label = "Waiting for CSV batch";
  if (!enabled) label = "Disabled";
  else if (!running) label = sender.last_exit_code > 0 ? "Failed" : "Paused";
  else if (delivery.state === "error") label = "Retry pending";
  else if (delivery.state === "running") label = delivery.stage;
  else if (delivery.stage === "ARCHIVE") label = "Archived";

  return (
    <Box sx={{ p: 2.5, border: "1px solid #364153", borderRadius: 2, bgcolor: "#182231", minWidth: 0 }}>
      <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 2 }}>
        <Typography sx={{ color: "#e2e8f0", fontWeight: 600 }}>File delivery log</Typography>
        <Chip size="small" label={label} sx={{ color: enabled && running ? colors[delivery.state] ?? "#cbd5e1" : "#cbd5e1", bgcolor: "#334155" }} />
      </Box>
      <Typography sx={{ color: "#94a3b8", fontSize: 13, my: 1.5 }}>
        {running && `Sender PID ${sender.pid} · `}Waiting for ZIP: {delivery.snapshots ?? 0} CSV · Pending batches: {delivery.batches ?? 0}
      </Typography>
      {enabled && (
        <Button
          variant="outlined"
          disabled={Boolean(busy)}
          sx={{ mb: 1.5, textTransform: "none" }}
          onClick={() => running
            ? runAction("sender-stop", "/api/admin/file-delivery", { method: "DELETE" })
            : runAction("sender-start", "/api/admin/file-delivery/start", { method: "POST" })}
        >
          {running ? "Pause delivery" : "Start delivery"}
        </Button>
      )}
      {sender.last_exit_code > 0 && sender.output?.length > 0 && (
        <Alert severity="error">{sender.output.at(-1)}</Alert>
      )}
      <Box
        aria-label="File delivery log"
        role="region"
        tabIndex={0}
        sx={{ p: 1.5, minHeight: 82, maxHeight: 250, overflow: "auto", overflowWrap: "anywhere",
          borderRadius: 1.5, bgcolor: "#0b1220", border: "1px solid #334155",
          color: "#cbd5e1", fontFamily: "monospace", fontSize: 12, lineHeight: 1.6 }}
      >
        {!events.length && (enabled ? "No delivery events yet." : "Encrypted delivery is disabled.")}
        {events.slice().reverse().map((event) => (
          <Box key={event.time + event.message}>
            <Box component="span" sx={{ color: "#94a3b8" }}>{formatTimestamp(event.time)} </Box>
            <Box component="span" sx={{ color: colors[event.state] ?? "#cbd5e1" }}>
              [{event.stage ?? "INFO"}] {event.message}
            </Box>
          </Box>
        ))}
      </Box>
    </Box>
  );
}

export default function AdminDataCollector({ requestJson, fieldSx }) {
  const [status, setStatus] = useState(emptyStatus);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [day, setDay] = useState("");
  const [settings, setSettings] = useState(null);

  const refresh = useCallback(async (showError = false) => {
    try {
      const payload = await requestJson("/api/admin/data-collector/status");
      setStatus(payload);
      setSettings((current) => current ?? payload.settings ?? null);
    } catch (requestError) {
      if (showError) setError(requestError.message);
    }
  }, [requestJson]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      if (!active) return;
      await refresh(true);
    };
    load();
    const intervalId = window.setInterval(() => refresh(false), 2000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [refresh]);

  const runAction = async (name, url, options) => {
    setBusy(name);
    setError("");
    setMessage("");
    try {
      const payload = await requestJson(url, options);
      setStatus(payload);
      if (name === "collector-save") setSettings(payload.settings);
      setMessage(payload.message || "Action completed.");
    } catch (requestError) {
      setError(requestError.message);
      await refresh(false);
    } finally {
      setBusy("");
    }
  };

  const collector = status.collector ?? emptyStatus.collector;
  const reconnecting = collector.running && collector.output?.findLast(
    (line) => line.startsWith("Modbus collection failed:") || line.startsWith("Collected rows:"),
  )?.startsWith("Modbus collection failed:");
  const fuel = status.fuel_calculation ?? emptyStatus.fuel_calculation;

  const updateSetting = (event) => {
    const { name, value } = event.target;
    setSettings((current) => ({ ...current, [name]: value }));
  };

  return (
    <Box sx={{
      display: "flex", flexDirection: "column", gap: 3, minWidth: 0,
      "& .MuiTextField-root:has(input:disabled)": {
        opacity: 0.65,
        pointerEvents: "none",
        userSelect: "none",
        "& .MuiInputBase-input": { WebkitTextFillColor: "#dbeafe", color: "#dbeafe" },
        "& .MuiInputLabel-root, & .MuiFormHelperText-root": { color: "#cbd5e1" },
        "& fieldset": { borderColor: "#475569" },
      },
    }}>
      {error && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="success">{message}</Alert>}

      <Box sx={{ p: 2.5, border: "1px solid #364153", borderRadius: 2, bgcolor: "#182231" }}>
        <Typography sx={{ color: "#e2e8f0", fontWeight: 600 }}>History data collection</Typography>
        <Typography sx={{ color: "#94a3b8", fontSize: 13, mt: 0.5, mb: 2 }}>
          Each Modbus reading is saved to SQLite and a timestamped CSV file. Stop collection to edit settings, then save and restart.
        </Typography>
        {settings && (
          <Box sx={{ mb: 2 }}>
            <FormControlLabel
              sx={{ color: "#e2e8f0", mb: 1.5 }}
              control={
                <Checkbox
                  checked={Boolean(settings.auto_start)}
                  disabled={Boolean(busy)}
                  onChange={(event) => {
                    const enabled = event.target.checked;
                    setSettings((current) => ({ ...current, auto_start: enabled }));
                    runAction("collector-auto-start", "/api/admin/data-collector/auto-start", {
                      method: "PUT",
                      body: JSON.stringify({ enabled }),
                    });
                  }}
                />
              }
              label="Automatically collect data after backend startup"
            />
            <Typography sx={{ color: "#94a3b8", fontSize: 12, mb: 2 }}>
              This setting is saved across reboots. If Modbus is unavailable, collection stays active and retries every 60 seconds.
            </Typography>
            <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" }, gap: 2, mb: 2 }}>
              <TextField
                required
                type="number"
                inputProps={{ min: 1, max: 86400, step: 1 }}
                sx={fieldSx}
                name="collection_interval_seconds"
                label="Modbus collection interval (seconds)"
                value={settings.collection_interval_seconds}
                onChange={updateSetting}
                disabled={collector.running || Boolean(busy)}
              />
              {settings.delivery && (
                <TextField
                  required
                  type="number"
                  inputProps={{ min: 1, max: 1440, step: 1 }}
                  sx={fieldSx}
                  name="zip_interval_minutes"
                  label="CSV ZIP interval (minutes)"
                  value={settings.delivery.zip_interval_minutes}
                  onChange={({ target }) => setSettings({
                    ...settings, delivery: { ...settings.delivery, zip_interval_minutes: target.value },
                  })}
                  disabled={collector.running || Boolean(busy)}
                  helperText="Applies when encrypted delivery is enabled."
                />
              )}
            </Box>
            <TextField
              disabled
              sx={fieldSx}
              fullWidth
              name="csv_directory"
              label="CSV storage directory"
              value={settings.csv_directory}
              helperText="Relative paths use the backend configuration base directory."
            />
            {settings.delivery && (
              <Box sx={{ mt: 2, borderTop: "1px solid #364153", pt: 1 }}>
                <FormControlLabel
                  sx={{ color: "#e2e8f0" }}
                  control={<Checkbox
                    checked={settings.delivery.enabled}
                    disabled={collector.running || Boolean(busy)}
                    onChange={({ target }) => setSettings({
                      ...settings, delivery: { ...settings.delivery, enabled: target.checked },
                    })}
                  />}
                  label="Sign, encrypt and send new CSV snapshots"
                />
                <Box>
                    <Typography sx={{ color: "#94a3b8", fontSize: 13, mb: 2 }}>
                      Delivery runs independently at backend startup. Pausing delivery keeps new CSV files queued.
                      Failed SCP transfers retry every minute.
                    </Typography>
                    <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", md: "minmax(280px, 1fr) 180px" }, gap: 2 }}>
                      {[
                        ["queue_directory", "Local queue directory", true],
                        ["archive_directory", "Sent ASC archive directory", true],
                        ["recipient", "GPG recipient", true],
                        ["prefix", "Filename prefix", true],
                        ["primary", "SCP server (user@host:/directory)"],
                        ["primary_port", "SCP port"],
                      ].map(([key, label, readOnly = false]) => (
                        <TextField
                          key={key}
                          sx={key.endsWith("_directory") ? { ...fieldSx, gridColumn: "1 / -1" } : fieldSx}
                          helperText={{
                            queue_directory: "Relative to CSV storage or absolute. ZIP and ASC processing uses .delivery inside this folder.",
                            archive_directory: "Absolute path. The encrypted file is saved here after a successful SCP transfer.",
                          }[key]}
                          required={!readOnly}
                          label={label}
                          value={settings.delivery[key]}
                          disabled={readOnly || collector.running || Boolean(busy)}
                          onChange={readOnly ? undefined : ({ target }) => setSettings({
                            ...settings, delivery: { ...settings.delivery, [key]: target.value },
                          })}
                        />
                      ))}
                    </Box>
                </Box>
              </Box>
            )}
          </Box>
        )}
        <Box sx={{ display: "flex", gap: 1.5, flexWrap: "wrap" }}>
          <Button
            variant="outlined"
            disabled={!settings || collector.running || Boolean(busy)}
            onClick={() => runAction("collector-save", "/api/admin/data-collector/settings", { method: "PUT", body: JSON.stringify(settings) })}
            sx={{ textTransform: "none" }}
          >
            {busy === "collector-save" ? "Saving..." : "Save settings"}
          </Button>
          <Button
            variant="contained"
            disabled={collector.running || Boolean(busy)}
            onClick={() => runAction("collector-start", "/api/admin/data-collector/start", { method: "POST" })}
            sx={{ textTransform: "none" }}
          >
            {busy === "collector-start" ? "Starting..." : "Start collection"}
          </Button>
          <Button
            variant="outlined"
            color="error"
            disabled={!collector.running || Boolean(busy)}
            onClick={() => runAction("collector-stop", "/api/admin/data-collector", { method: "DELETE" })}
            sx={{ textTransform: "none" }}
          >
            {busy === "collector-stop" ? "Stopping..." : "Stop collection"}
          </Button>
        </Box>
      </Box>

      {reconnecting && <Alert severity="warning">Modbus unavailable. The collector retries every 60 seconds.</Alert>}
      <ProcessStatus title="Modbus CSV/SQLite collector" process={collector} />

      <DeliveryLog
        delivery={status.delivery_status}
        enabled={status.settings?.delivery?.enabled}
        sender={status.sender}
        busy={busy}
        runAction={runAction}
      />

      <Box sx={{ p: 2.5, border: "1px solid #364153", borderRadius: 2, bgcolor: "#182231" }}>
        <Typography sx={{ color: "#e2e8f0", fontWeight: 600 }}>Daily fuel consumption</Typography>
        <Typography sx={{ color: "#94a3b8", fontSize: 13, mt: 0.5, mb: 2 }}>
          All available UTC days are recalculated automatically every 8 hours.
          {fuel.next_run && ` Next automatic run: ${formatTimestamp(fuel.next_run)} (local time).`}
        </Typography>
        <Typography sx={{ color: "#94a3b8", fontSize: 13, mb: 2 }}>
          For a manual calculation, choose a UTC day or leave it blank for all days.
        </Typography>
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, flexWrap: "wrap" }}>
          <TextField
            sx={{ ...fieldSx, width: 220 }}
            label="UTC day (optional)"
            type="date"
            value={day}
            onChange={(event) => setDay(event.target.value)}
            InputLabelProps={{ shrink: true }}
          />
          <Button
            variant="contained"
            disabled={fuel.running || Boolean(busy)}
            onClick={() => runAction("fuel-start", "/api/admin/fuel-calculation/start", { method: "POST", body: JSON.stringify({ day: day || null }) })}
            sx={{ textTransform: "none" }}
          >
            {busy === "fuel-start" ? "Starting..." : "Calculate now"}
          </Button>
          {fuel.running && (
            <Button
              variant="outlined"
              color="error"
              disabled={Boolean(busy)}
              onClick={() => runAction("fuel-stop", "/api/admin/fuel-calculation", { method: "DELETE" })}
              sx={{ textTransform: "none" }}
            >
              Stop calculation
            </Button>
          )}
        </Box>
      </Box>

      <ProcessStatus title="Fuel consumption calculation" process={fuel} />
    </Box>
  );
}
