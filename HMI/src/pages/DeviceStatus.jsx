import { useMemo, useState } from "react";
import PropTypes from "prop-types";
import { Box, Typography } from "@mui/material";
import PageLayout from "../components/PageLayout";
import DashboardButton from "../components/DashboardButton";
import { usePolledPagePayload } from "../hooks/usePolledPagePayload";
import { groupSummary, deviceSummary, filterSections } from "../utils/deviceStatus";

/**
 * Device status, built from pages.json -> "device_status":
 *   groups[] -> sections[] -> devices[] -> states[] ({role, text, label, value})
 * Adding equipment only needs a config change.
 */

// Colour of a state chip when its bit is ON, by role.
const ROLE_STYLES = {
  auto: { on: "#2563eb", text: "#eff6ff" },
  start: { on: "#0d9488", text: "#f0fdfa" },
  stop: { on: "#b45309", text: "#fffbeb" },
  run: { on: "#16a34a", text: "#f0fdf4" },
  switch: { on: "#65a30d", text: "#f7fee7" },
  alarm: { on: "#ea580c", text: "#fff7ed" },
  trip: { on: "#dc2626", text: "#fef2f2" },
};

const formatValue = (value, precision) => {
  const number = Number(value);
  if (value === null || value === undefined || !Number.isFinite(number)) return "--";
  if (Number.isInteger(precision)) return number.toFixed(precision);
  return Number.isInteger(number) ? String(number) : number.toFixed(2);
};

const StateChip = ({ state }) => {
  if (state.role === "value") {
    return (
      <Box
        title={state.label}
        className="flex min-h-9 min-w-[64px] flex-col items-center justify-center rounded-[8px] border border-solid border-[#334155] bg-[#0b1220] px-2 py-1"
      >
        <span className="text-[10px] font-semibold text-[#94a3b8]">{state.text}</span>
        <span className="text-[15px] font-bold text-[#f8fafc]">
          {formatValue(state.value, state.precision)}
          {state.unit ? <span className="ml-1 text-[10px] font-semibold text-[#94a3b8]">{state.unit}</span> : null}
        </span>
      </Box>
    );
  }
  const isOn = Boolean(state.value);
  const style = ROLE_STYLES[state.role] ?? ROLE_STYLES.run;
  return (
    <Box
      component="span"
      title={`${state.label}: ${isOn ? "ON" : "OFF"}`}
      className={`flex min-h-9 min-w-[58px] items-center justify-center rounded-[8px] border border-solid px-2 text-[11px] font-bold tracking-[0.04em] ${
        isOn && state.role === "trip" ? "device-chip-blink" : ""
      }`}
      sx={{
        backgroundColor: isOn ? style.on : "#111827",
        borderColor: isOn ? style.on : "#2b3646",
        color: isOn ? style.text : "#5b6b80",
        boxShadow: isOn ? `0 0 12px ${style.on}66` : "none",
      }}
    >
      {state.text}
    </Box>
  );
};

StateChip.propTypes = {
  state: PropTypes.shape({
    role: PropTypes.string,
    text: PropTypes.string,
    label: PropTypes.string,
    value: PropTypes.oneOfType([PropTypes.number, PropTypes.bool]),
    unit: PropTypes.string,
    precision: PropTypes.number,
  }).isRequired,
};

const DeviceCard = ({ device }) => {
  const { tripped, running } = deviceSummary(device);
  const borderColor = tripped ? "#ef4444" : running ? "#22c55e80" : "#334155";
  return (
    <Box
      className="flex flex-col gap-2 rounded-[12px] border border-solid bg-[#0f172acc] p-3"
      sx={{ borderColor, boxShadow: tripped ? "0 0 0 1px #ef4444, 0 0 18px #ef444440" : "none" }}
    >
      <Typography className="text-[14px] font-semibold leading-5 text-[#e2e8f0]" title={device.name}>
        {device.name}
      </Typography>
      <Box className="flex flex-wrap gap-1.5">
        {device.states.map((state, index) => (
          <StateChip key={`${state.text}-${index}`} state={state} />
        ))}
      </Box>
    </Box>
  );
};

DeviceCard.propTypes = { device: PropTypes.object.isRequired };

/** Small tiles for long lists of single on/off points (heat trace). */
const CompactTile = ({ device }) => {
  const state = device.states[0] ?? {};
  const isOn = Boolean(state.value);
  return (
    <Box
      title={`${state.label}: ${isOn ? "ON" : "OFF"}`}
      className="flex min-h-12 items-center justify-between gap-2 rounded-[10px] border border-solid px-3"
      sx={{
        backgroundColor: isOn ? "#65a30d33" : "#0f172acc",
        borderColor: isOn ? "#84cc16" : "#334155",
      }}
    >
      <span className="text-[14px] font-semibold text-[#e2e8f0]">{device.name}</span>
      <span
        className="h-3.5 w-3.5 rounded-full"
        style={{ backgroundColor: isOn ? "#a3e635" : "#334155", boxShadow: isOn ? "0 0 10px #a3e635" : "none" }}
      />
    </Box>
  );
};

CompactTile.propTypes = { device: PropTypes.object.isRequired };

const SectionBlock = ({ section }) => (
  <Box className="flex flex-col gap-2">
    <Typography className="text-[13px] font-bold uppercase tracking-[0.08em] text-[#93c5fd]">
      {section.title}
    </Typography>
    <Box
      className={
        section.compact
          ? "grid gap-2 grid-cols-[repeat(auto-fill,minmax(120px,1fr))]"
          : "grid gap-3 grid-cols-[repeat(auto-fill,minmax(320px,1fr))]"
      }
    >
      {section.devices.map((device) =>
        section.compact ? (
          <CompactTile key={device.name} device={device} />
        ) : (
          <DeviceCard key={device.name} device={device} />
        )
      )}
    </Box>
  </Box>
);

SectionBlock.propTypes = { section: PropTypes.object.isRequired };

const CountBadge = ({ count, color }) =>
  count > 0 ? (
    <span className="ml-2 rounded-full px-2 py-0.5 text-[11px] font-bold text-white" style={{ backgroundColor: color }}>
      {count}
    </span>
  ) : null;

CountBadge.propTypes = { count: PropTypes.number.isRequired, color: PropTypes.string.isRequired };

const DeviceStatus = () => {
  const { payload, error, lastUpdated, pollIntervalMs } = usePolledPagePayload("device_status");
  const modbusConnected = error ? false : payload ? true : null;
  const groups = useMemo(() => payload?.sections?.groups ?? [], [payload]);
  const [selectedKey, setSelectedKey] = useState("generators");
  const [faultsOnly, setFaultsOnly] = useState(false);

  const selected = groups.find((group) => group.key === selectedKey) ?? groups[0];
  const totals = useMemo(() => groupSummary({ sections: groups.flatMap((group) => group.sections) }), [groups]);
  const sections = useMemo(() => filterSections(selected?.sections ?? [], faultsOnly), [selected, faultsOnly]);

  return (
    <PageLayout layout="fixed" modbusConnected={modbusConnected} lastUpdated={lastUpdated} pollIntervalMs={pollIntervalMs}>
      <section className="h-[948px] w-[1696px] overflow-hidden shrink-0 flex items-start !p-4 box-border gap-4 max-w-full text-left text-[#f8fafc] font-[Roboto] mq925:h-auto">
        <Box
          className="h-[916px] flex-1 rounded-[10px] bg-[#1e2939] border-[#364153] border-solid border-[1px] box-border flex flex-col !p-5 max-w-full gap-4 overflow-hidden"
          sx={{
            "@keyframes deviceChipBlink": { "0%, 100%": { opacity: 1 }, "50%": { opacity: 0.45 } },
            "& .device-chip-blink": { animation: "deviceChipBlink 1s ease-in-out infinite" },
          }}
        >
          <Box className="flex flex-wrap items-center justify-between gap-3">
            <Box className="flex flex-wrap items-center gap-2">
              {groups.map((group) => {
                const summary = groupSummary(group);
                return (
                  <DashboardButton key={group.key} active={group.key === selected?.key} onClick={() => setSelectedKey(group.key)}>
                    {group.title}
                    <CountBadge count={summary.tripped} color="#dc2626" />
                  </DashboardButton>
                );
              })}
            </Box>
            <Box className="flex items-center gap-3">
              <Typography className="text-[14px] text-[#cbd5e1]">
                Running <b className="text-[#4ade80]">{totals.running}</b>
                <span className="mx-2 text-[#475569]">|</span>
                Tripped <b className={totals.tripped ? "text-[#f87171]" : "text-[#cbd5e1]"}>{totals.tripped}</b>
              </Typography>
              <DashboardButton active={faultsOnly} onClick={() => setFaultsOnly((value) => !value)}>
                Faults only
              </DashboardButton>
            </Box>
          </Box>

          {error ? (
            <Typography className="text-[13px] text-[#fca5a5]">PLC data unavailable: {error}</Typography>
          ) : null}

          <Box className="flex-1 overflow-y-auto pr-1 flex flex-col gap-5" sx={{ touchAction: "pan-y" }}>
            {!payload && !error ? <Typography className="text-[#94a3b8]">Loading device status…</Typography> : null}
            {sections.map((section) => (
              <SectionBlock key={section.title} section={section} />
            ))}
            {payload && faultsOnly && sections.length === 0 ? (
              <Typography className="text-[15px] text-[#86efac]">No tripped or alarmed equipment in this group.</Typography>
            ) : null}
          </Box>
        </Box>
      </section>
    </PageLayout>
  );
};

export default DeviceStatus;
