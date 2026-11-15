import { useMemo, useState } from "react";
import PropTypes from "prop-types";
import { Box, Typography } from "@mui/material";
import PageLayout from "../components/PageLayout";
import { usePolledPagePayload } from "../hooks/usePolledPagePayload";
import { deviceSummary, filterSections, groupSummary, rowSlots } from "../utils/deviceStatus";

/**
 * Device status on one fixed kiosk screen (no scrolling), built from
 * pages.json -> "device_status": groups[] -> columns[] -> sections[] -> devices[] -> states[].
 * Each group is laid out as 4 screen columns; a section may set "span": 2.
 */

// Colour of a state chip when its bit is ON, by role.
const ROLE_COLORS = {
  auto: "#2563eb",
  start: "#0d9488",
  stop: "#b45309",
  run: "#16a34a",
  switch: "#65a30d",
  alarm: "#ea580c",
  trip: "#dc2626",
};

const formatValue = (value, precision) => {
  const number = Number(value);
  if (value === null || value === undefined || !Number.isFinite(number)) return "--";
  if (Number.isInteger(precision)) return number.toFixed(precision);
  return Number.isInteger(number) ? String(number) : number.toFixed(2);
};

const chipBase =
  "flex h-[22px] w-[40px] shrink-0 items-center justify-center rounded-[5px] border border-solid text-[9px] font-bold tracking-[0.03em]";

const StateChip = ({ state }) => {
  if (!state) {
    return <span className={`${chipBase} border-transparent`} />;
  }
  if (state.role === "value") {
    return (
      <span
        title={state.label}
        className="flex h-[22px] shrink-0 items-center gap-1 rounded-[5px] border border-solid border-[#334155] bg-[#0b1220] px-1.5 text-[10px]"
      >
        <span className="font-semibold text-[#94a3b8]">{state.text}</span>
        <span className="font-bold text-[#f8fafc]">{formatValue(state.value, state.precision)}</span>
        {state.unit ? <span className="text-[9px] text-[#94a3b8]">{state.unit}</span> : null}
      </span>
    );
  }
  const isOn = Boolean(state.value);
  const color = ROLE_COLORS[state.role] ?? ROLE_COLORS.run;
  return (
    <Box
      component="span"
      title={`${state.label}: ${isOn ? "ON" : "OFF"}`}
      className={`${chipBase} ${isOn && state.role === "trip" ? "device-chip-blink" : ""}`}
      sx={{
        backgroundColor: isOn ? color : "#111827",
        borderColor: isOn ? color : "#253041",
        color: isOn ? "#ffffff" : "#5b6b80",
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
  }),
};

const DeviceRow = ({ device, fill }) => {
  const { tripped, running } = deviceSummary(device);
  return (
    <Box
      className={`flex items-center gap-2 rounded-[6px] border-l-[3px] border-solid pl-2 pr-1 ${fill ? "min-h-[30px] max-h-[46px] flex-1" : "h-[40px] shrink-0"}`}
      sx={{
        borderLeftColor: tripped ? "#ef4444" : running ? "#22c55e" : "transparent",
        backgroundColor: tripped ? "rgba(239, 68, 68, 0.12)" : "rgba(15, 23, 42, 0.55)",
      }}
    >
      <span title={device.name} className="min-w-0 flex-1 truncate text-[13px] font-medium text-[#dbe4ee]">
        {device.name}
      </span>
      <span className="flex shrink-0 gap-1">
        {rowSlots(device).map((state, index) => (
          <StateChip key={index} state={state} />
        ))}
      </span>
    </Box>
  );
};

DeviceRow.propTypes = { device: PropTypes.object.isRequired, fill: PropTypes.bool };

/** Small tiles for long lists of single on/off points (heat trace). */
const CompactTile = ({ device }) => {
  const state = device.states[0] ?? {};
  const isOn = Boolean(state.value);
  return (
    <Box
      title={`${state.label}: ${isOn ? "ON" : "OFF"}`}
      className="flex h-[40px] items-center justify-between gap-1 rounded-[6px] border border-solid px-2"
      sx={{ backgroundColor: isOn ? "#65a30d2e" : "rgba(15, 23, 42, 0.55)", borderColor: isOn ? "#84cc16" : "#253041" }}
    >
      <span className="text-[11px] font-semibold text-[#dbe4ee]">{device.name}</span>
      <span
        className="h-2.5 w-2.5 rounded-full"
        style={{ backgroundColor: isOn ? "#a3e635" : "#334155", boxShadow: isOn ? "0 0 8px #a3e635" : "none" }}
      />
    </Box>
  );
};

CompactTile.propTypes = { device: PropTypes.object.isRequired };

const SectionBlock = ({ section, fill }) => {
  const isTileList = Boolean(section.compact);
  return (
    <Box className="flex min-h-0 flex-col gap-1" sx={{ flexGrow: fill && !isTileList ? 1 : 0 }}>
      <Typography className="!text-[11px] !font-bold uppercase tracking-[0.08em] text-[#93c5fd]">{section.title}</Typography>
      {isTileList ? (
        <Box className="grid grid-cols-6 gap-1">
          {section.devices.map((device) => (
            <CompactTile key={device.name} device={device} />
          ))}
        </Box>
      ) : (
        <Box className="flex min-h-0 flex-1 flex-col gap-1">
          {section.devices.map((device) => (
            <DeviceRow key={device.name} device={device} fill={fill} />
          ))}
        </Box>
      )}
    </Box>
  );
};

SectionBlock.propTypes = { section: PropTypes.object.isRequired, fill: PropTypes.bool };

const GroupTab = ({ group, active, onClick }) => {
  const { tripped } = groupSummary(group);
  return (
    <Box
      component="button"
      type="button"
      onClick={onClick}
      className="flex h-9 items-center gap-2 rounded-[8px] border border-solid px-4 text-[13px] font-semibold"
      sx={{
        background: active ? "#2563eb" : "#0f172a",
        borderColor: active ? "#60a5fa" : "#334155",
        color: active ? "#ffffff" : "#cbd5e1",
        cursor: "pointer",
      }}
    >
      {group.title}
      {tripped > 0 ? (
        <span className="rounded-full bg-[#dc2626] px-1.5 text-[10px] font-bold leading-4 text-white">{tripped}</span>
      ) : null}
    </Box>
  );
};

GroupTab.propTypes = { group: PropTypes.object.isRequired, active: PropTypes.bool, onClick: PropTypes.func };

const LEGEND = [
  ["AUTO", "auto"], ["START", "start"], ["STOP", "stop"], ["RUN", "run"], ["SWITCH", "switch"], ["ALARM", "alarm"], ["TRIP", "trip"],
];

const DeviceStatus = () => {
  const { payload, error, lastUpdated, pollIntervalMs } = usePolledPagePayload("device_status");
  const modbusConnected = error ? false : payload ? true : null;
  const groups = useMemo(() => payload?.sections?.groups ?? [], [payload]);
  const [selectedKey, setSelectedKey] = useState("group_1");
  const [faultsOnly, setFaultsOnly] = useState(false);

  const selected = groups.find((group) => group.key === selectedKey) ?? groups[0];
  const totals = useMemo(
    () => groups.reduce((sum, group) => {
      const summary = groupSummary(group);
      return { running: sum.running + summary.running, tripped: sum.tripped + summary.tripped };
    }, { running: 0, tripped: 0 }),
    [groups]
  );

  return (
    <PageLayout layout="fixed" modbusConnected={modbusConnected} lastUpdated={lastUpdated} pollIntervalMs={pollIntervalMs}>
      <section className="h-[948px] w-[1696px] overflow-hidden shrink-0 flex items-start !p-4 box-border max-w-full text-left text-[#f8fafc] font-[Roboto]">
        <Box
          className="h-[916px] flex-1 rounded-[10px] bg-[#1e2939] border-[#364153] border-solid border-[1px] box-border flex flex-col !p-4 gap-3 overflow-hidden"
          sx={{
            "@keyframes deviceChipBlink": { "0%, 100%": { opacity: 1 }, "50%": { opacity: 0.4 } },
            "& .device-chip-blink": { animation: "deviceChipBlink 1s ease-in-out infinite" },
          }}
        >
          <Box className="flex items-center justify-between gap-3">
            <Box className="flex items-center gap-2">
              {groups.map((group) => (
                <GroupTab key={group.key} group={group} active={group.key === selected?.key} onClick={() => setSelectedKey(group.key)} />
              ))}
            </Box>
            <Box className="flex items-center gap-3 text-[12px] text-[#94a3b8]">
              {LEGEND.map(([text, role]) => (
                <span key={role} className="flex items-center gap-1">
                  <span className="h-2.5 w-2.5 rounded-[3px]" style={{ backgroundColor: ROLE_COLORS[role] }} />
                  {text}
                </span>
              ))}
              <span className="ml-2 text-[13px] text-[#cbd5e1]">
                Running <b className="text-[#4ade80]">{totals.running}</b>
                <span className="mx-1.5 text-[#475569]">|</span>
                Tripped <b className={totals.tripped ? "text-[#f87171]" : "text-[#cbd5e1]"}>{totals.tripped}</b>
              </span>
              <Box
                component="button"
                type="button"
                onClick={() => setFaultsOnly((value) => !value)}
                className="h-9 rounded-[8px] border border-solid px-3 text-[13px] font-semibold"
                sx={{
                  background: faultsOnly ? "#dc2626" : "#0f172a",
                  borderColor: faultsOnly ? "#f87171" : "#334155",
                  color: faultsOnly ? "#ffffff" : "#cbd5e1",
                  cursor: "pointer",
                }}
              >
                Faults only
              </Box>
            </Box>
          </Box>

          {error ? <Typography className="!text-[12px] text-[#fca5a5]">PLC data unavailable: {error}</Typography> : null}
          {!payload && !error ? <Typography className="text-[#94a3b8]">Loading device status…</Typography> : null}

          <Box className="grid flex-1 min-h-0 grid-cols-4 gap-3 overflow-hidden">
            {(selected?.columns ?? []).map((column, columnIndex) => {
              const sections = filterSections(column, faultsOnly);
              const span = column.some((section) => section.span === 2) ? "col-span-2" : "";
              return (
                <Box
                  key={columnIndex}
                  className={`flex min-h-0 flex-col gap-3 rounded-[10px] border border-solid border-[#2b3646] bg-[#141d2b] p-2.5 ${span}`}
                >
                  {sections.map((section) => (
                    <SectionBlock key={section.title} section={section} fill={sections.length === 1} />
                  ))}
                  {faultsOnly && sections.length === 0 ? (
                    <Typography className="!text-[12px] text-[#86efac]">No faults</Typography>
                  ) : null}
                </Box>
              );
            })}
          </Box>
        </Box>
      </section>
    </PageLayout>
  );
};

export default DeviceStatus;
