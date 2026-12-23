import { useState } from "react";
import PropTypes from "prop-types";
import { Alert, Box, CircularProgress, Typography } from "@mui/material";
import { requestJson } from "../services/api";
import { usePolling } from "../hooks/usePolling";
import { serviceRows } from "../utils/serviceHealth";

const green = "#65e6b1";
const amber = "#ffbe65";
const red = "#ff8585";
const muted = "#a8b8ce";
const panel = { bgcolor: "#132032", borderRadius: 2, border: "1px solid #384961" };
const metric = (number, unit) => Number.isFinite(number) ? number.toFixed(1) + unit : "Unavailable";
const tone = (value) => {
  if (["Running", "Writing"].includes(value)) return green;
  if (value === "Scheduled") return "#91caff";
  if (["Stopped", "Disabled"].includes(value)) return muted;
  return value === "Failed" ? red : amber;
};

export default function AdminHealth({ onExpired }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  usePolling(async (active) => {
    try {
      const result = await requestJson("/api/admin/health", { signal: AbortSignal.timeout(9000) });
      if (active()) {
        setData(result);
        setError("");
      }
    } catch (err) {
      if (!active()) return;
      if (err.status === 401) return onExpired();
      setError(err.message);
    }
  }, 5000);

  if (error) return <Alert severity="warning">Health data unavailable. Retrying… {error}</Alert>;
  if (!data) return <CircularProgress aria-label="Checking system health" />;
  const { cpu, memory } = data;
  const flags = [
    cpu.throttled && "Throttled", cpu.under_voltage && "Low voltage",
    cpu.frequency_capped && "Frequency capped", cpu.soft_temp_limit && "Temperature limit",
  ].filter(Boolean);
  const metrics = [
    ["CPU temperature", metric(cpu.temperature_c, " °C"), cpu.throttled ? red : cpu.soft_temp_limit ? amber : undefined],
    ["CPU usage", metric(cpu.busy_pct, "%")],
    ["CPU frequency", metric(cpu.frequency_khz / 1000, " MHz")],
    ["RAM usage", metric(memory.used_pct, "%")],
    ["CPU status", flags.join(" · ") || (cpu.throttle_mask ? "Normal" : "Unavailable"),
      cpu.throttled || cpu.under_voltage ? red : flags.length ? amber : cpu.throttle_mask ? green : muted],
  ];
  const updated = new Date(data.time).toLocaleTimeString("en-GB", { timeZone: "Asia/Singapore" });
  return <Box sx={{ color: "#f1f5fa" }}>
    <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr 1fr", md: "repeat(5, 1fr)" }, gap: 1.5 }}>
      {metrics.map(([name, value, color]) => <Box key={name} sx={{ ...panel, p: 2 }}>
        <Typography sx={{ color: muted, fontSize: 14 }}>{name}</Typography>
        <Typography sx={{ fontSize: value.length > 13 ? 17 : 23, mt: 1, fontWeight: 600, color }}>{value}</Typography>
      </Box>)}
    </Box>
    <Box sx={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", alignItems: "center", gap: 1, mt: 3, mb: 1.5 }}>
      <Typography variant="h6">Services</Typography>
      <Typography sx={{ fontSize: 14, color: muted }}>Updated {updated} SGT · Every 5 seconds</Typography>
    </Box>
    <Box sx={{ ...panel, overflow: "hidden" }}>
      {serviceRows(data).map(([name, state, pid, detail]) => {
        const color = tone(state);
        return <Box key={name} sx={{ display: "grid", gridTemplateColumns: { xs: "1fr auto", md: "1.3fr 126px 110px 3fr" },
          gap: 1.5, alignItems: "center", p: 2, "&:not(:last-child)": { borderBottom: "1px solid #324157" } }}>
          <Typography sx={{ fontWeight: 500 }}>{name}</Typography>
          <Box sx={{ color, bgcolor: color + "18", px: 1.5, py: 0.6, borderRadius: 5, fontWeight: 500, fontSize: 14, justifySelf: "start" }}>{state}</Box>
          <Typography sx={{ color: muted, fontSize: 14 }}>{pid ? `PID ${pid}` : "—"}</Typography>
          <Typography sx={{ color: "#cad6e6", fontSize: 14, gridColumn: { xs: "1 / -1", md: "auto" } }}>{detail}</Typography>
        </Box>;
      })}
    </Box>
  </Box>;
}

AdminHealth.propTypes = { onExpired: PropTypes.func.isRequired };
