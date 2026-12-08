import { useEffect, useMemo, useState } from "react";
import PropTypes from "prop-types";
import { Box, CircularProgress, Typography } from "@mui/material";
import PageLayout from "./PageLayout";
import DashboardButton from "./DashboardButton";
import TimeSeriesLineChart from "./TimeSeriesLineChart";
import { usePolling, useModbusStatus } from "../hooks/usePolling";
import {
  fromUtcInputValue,
  getLatestTimestampMs,
  mergeTrendPayload,
  shiftUtcInputValue,
  toUtcInputValue,
} from "../utils/trendData";

const LIVE_POLL_INTERVAL_MS = 6000;
const LIVE_VIEWPORT_LATEST_DATA_RATIO = 2 / 3;
const MAX_RANGE_MS = 7 * 24 * 3600000;
const DEFAULT_ENGINES = [1, 2, 3, 4];

const isRangeTooLong = (startMs, endMs) => endMs - startMs >= MAX_RANGE_MS;
const buildEngineLabel = (engineNumber) => `Engine ${engineNumber}`;

const LIVE_BUTTON_SX = {
  background: "linear-gradient(135deg, #dc2626 0%, #b91c1c 100%)",
  borderColor: "#f87171",
  boxShadow: "0 10px 24px rgba(220, 38, 38, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.12)",
  color: "#ffffff",
};

const buildChartData = (records, seriesConfig) => {
  const rowsByTimestamp = new Map();
  (Array.isArray(records) ? records : []).forEach((record) => {
    const seriesItem = seriesConfig.find((item) => item.channelDescription === record.channelDescription);
    if (!seriesItem) {
      return;
    }
    const timestampMs = Number(record.timestampMs ?? 0);
    const row = rowsByTimestamp.get(timestampMs) ?? { timestampLabel: record.timestampLabel, timestampMs };
    row[seriesItem.dataKey] = seriesItem.transformValue
      ? seriesItem.transformValue(record.value, record.unit)
      : Number(record.value ?? 0);
    rowsByTimestamp.set(timestampMs, row);
  });
  return Array.from(rowsByTimestamp.values()).sort((left, right) => left.timestampMs - right.timestampMs);
};

const buildChartSeries = (records, seriesConfig) =>
  seriesConfig.map((seriesItem) => {
    const first = (Array.isArray(records) ? records : []).find(
      (record) => record.channelDescription === seriesItem.channelDescription
    );
    return {
      name: first?.channelDescription ?? seriesItem.name,
      dataKey: seriesItem.dataKey,
      color: seriesItem.color,
      unit: first?.unit ?? seriesItem.defaultUnit,
      precision: seriesItem.precision,
      yAxisIndex: seriesItem.yAxisIndex,
    };
  });

/**
 * History chart of several channels for one engine, with UTC range
 * selection, ±24 h shift, engine buttons and a live-append mode.
 * PressureTrend and ExhTempTrend are thin wrappers that pass their series.
 */
const TrendPage = ({ fetchHistory, series: seriesConfig, chartTitle, yAxes, subjectLabel }) => {
  const modbusConnected = useModbusStatus();
  const [payload, setPayload] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [lastUpdated, setLastUpdated] = useState(null);
  const [draftStartInput, setDraftStartInput] = useState("");
  const [draftEndInput, setDraftEndInput] = useState("");
  const [appliedRange, setAppliedRange] = useState(null);
  const [selectedEngine, setSelectedEngine] = useState(1);
  const [isLiveMode, setIsLiveMode] = useState(false);

  const channelDescriptions = useMemo(
    () => seriesConfig.map((item) => item.channelDescription),
    [seriesConfig]
  );

  // Load the selected range (or the latest window) whenever the selection changes.
  useEffect(() => {
    let isActive = true;
    const load = async () => {
      setIsLoading(true);
      try {
        const nextPayload = await fetchHistory({
          engine: selectedEngine,
          channelDescriptions,
          ...(appliedRange
            ? {
                startTime: new Date(appliedRange.startMs).toISOString(),
                endTime: new Date(appliedRange.endMs).toISOString(),
              }
            : {}),
        });
        if (!isActive) return;
        setPayload(nextPayload);
        setError("");
        setLastUpdated(new Date());
        setDraftStartInput((current) => current || toUtcInputValue(nextPayload?.meta?.rangeStartMs));
        setDraftEndInput((current) => current || toUtcInputValue(nextPayload?.meta?.rangeEndMs));
      } catch (loadError) {
        if (!isActive) return;
        setPayload(null);
        setError(loadError instanceof Error ? loadError.message : `Failed to load ${subjectLabel} history data.`);
      } finally {
        if (isActive) setIsLoading(false);
      }
    };
    load();
    return () => {
      isActive = false;
    };
  }, [appliedRange, selectedEngine, fetchHistory, channelDescriptions, subjectLabel]);

  const availableEngines = payload?.engines?.length ? payload.engines : DEFAULT_ENGINES;

  useEffect(() => {
    if (payload?.engines?.length && !payload.engines.includes(selectedEngine)) {
      setSelectedEngine(payload.engines[0]);
    }
  }, [payload, selectedEngine]);

  // Live mode: append records newer than the latest one every few seconds.
  usePolling(
    async (isActive) => {
      try {
        const latestTimestampMs = getLatestTimestampMs(payload?.records);
        const nextPayload = await fetchHistory({
          engine: selectedEngine,
          channelDescriptions,
          startTime: new Date(latestTimestampMs || Date.now()).toISOString(),
          endTime: new Date().toISOString(),
        });
        if (!isActive()) return;
        setPayload((current) => mergeTrendPayload(current, nextPayload));
        setLastUpdated(new Date());
        setError("");
        setDraftEndInput((current) => toUtcInputValue(nextPayload?.meta?.rangeEndMs) || current);
      } catch (loadError) {
        if (!isActive()) return;
        setError(loadError instanceof Error ? loadError.message : `Failed to update live ${subjectLabel} data.`);
      }
    },
    LIVE_POLL_INTERVAL_MS,
    { enabled: isLiveMode && !isLoading && Boolean(payload), immediate: false }
  );

  const effectiveSelectedEngine = availableEngines.includes(selectedEngine) ? selectedEngine : availableEngines[0];
  const chartData = useMemo(() => buildChartData(payload?.records, seriesConfig), [payload, seriesConfig]);
  const chartSeries = useMemo(() => buildChartSeries(payload?.records, seriesConfig), [payload, seriesConfig]);

  // In live mode keep the newest data at 2/3 of the chart width.
  const chartRange = useMemo(() => {
    const startMs = payload?.meta?.rangeStartMs ?? null;
    const endMs = payload?.meta?.rangeEndMs ?? null;
    if (!isLiveMode || !startMs || !endMs || endMs <= startMs) {
      return { rangeStartMs: startMs, rangeEndMs: endMs };
    }
    const latestMs = Math.max(getLatestTimestampMs(payload?.records), Number(endMs));
    const elapsedMs = latestMs - Number(startMs);
    if (elapsedMs <= 0) {
      return { rangeStartMs: startMs, rangeEndMs: endMs };
    }
    return {
      rangeStartMs: Number(startMs),
      rangeEndMs: Math.max(Number(startMs) + elapsedMs / LIVE_VIEWPORT_LATEST_DATA_RATIO, Number(endMs)),
    };
  }, [isLiveMode, payload]);

  const applyRange = (startMs, endMs, invalidMessage) => {
    if (invalidMessage) {
      setError(invalidMessage);
      return;
    }
    if (isRangeTooLong(startMs, endMs)) {
      setError("Selected UTC range must be shorter than 7 days.");
      return;
    }
    setError("");
    setAppliedRange({ startMs, endMs });
  };

  const handleApplyRange = () => {
    const startMs = fromUtcInputValue(draftStartInput);
    const endMs = fromUtcInputValue(draftEndInput);
    applyRange(
      startMs,
      endMs,
      !startMs || !endMs
        ? "Both From (UTC) and To (UTC) are required."
        : startMs >= endMs
          ? "From (UTC) must be earlier than To (UTC)."
          : null
    );
  };

  const handleShiftRange = (direction) => {
    const nextStartInput = shiftUtcInputValue(draftStartInput, 24 * direction);
    const nextEndInput = shiftUtcInputValue(draftEndInput, 24 * direction);
    const startMs = fromUtcInputValue(nextStartInput);
    const endMs = fromUtcInputValue(nextEndInput);
    setDraftStartInput(nextStartInput);
    setDraftEndInput(nextEndInput);
    applyRange(startMs, endMs, !startMs || !endMs || startMs >= endMs ? "Unable to shift the selected UTC range." : null);
  };

  const engineLabel = buildEngineLabel(effectiveSelectedEngine);

  return (
    <PageLayout
      layout="fluid"
      modbusConnected={modbusConnected}
      lastUpdated={lastUpdated}
      pollIntervalMs={isLiveMode ? LIVE_POLL_INTERVAL_MS : null}
    >
      <section className="flex-1 overflow-hidden flex items-start justify-center !p-4 box-border gap-4 max-w-full text-left text-[#f8fafc] font-[Roboto] mq925:h-auto">
        <Box className="relative flex-1 min-h-[916px] overflow-auto rounded-[10px] bg-[#1e2939] border-[#364153] border-solid border-[1px] box-border flex flex-col items-start !p-6 max-w-full shrink-0">
          {isLoading ? (
            <Box className="absolute inset-0 z-10 flex items-center justify-center rounded-[10px] bg-[#0f172ab3] backdrop-blur-[2px]">
              <Box className="flex flex-col items-center gap-3 rounded-[14px] border border-[#334155] bg-[#111827] !px-6 !py-5 shadow-[0_18px_40px_rgba(15,23,42,0.45)]">
                <CircularProgress size={40} thickness={4.5} sx={{ color: "#38bdf8" }} />
                <Typography className="text-[14px] font-semibold text-[#dbeafe]">Loading data</Typography>
              </Box>
            </Box>
          ) : null}
          <Box className="w-full flex flex-col gap-6">
            <Box className="w-full flex flex-col gap-4">
              <Box className="w-full rounded-[14px] border border-[#334155] bg-[#111827] !px-3 !py-3">
                <Box className="flex flex-col gap-3">
                  <Box className="flex flex-wrap items-center gap-3">
                    {[
                      ["From (UTC)", draftStartInput, setDraftStartInput],
                      ["To (UTC)", draftEndInput, setDraftEndInput],
                    ].map(([label, value, setValue]) => (
                      <Box
                        key={label}
                        className="flex items-center gap-2 rounded-[12px] border border-[#334155] bg-[#0b1220] !px-3 !py-2"
                      >
                        <Typography className="text-[13px] font-semibold text-[#8fb4ef]">{label}</Typography>
                        <input
                          type="datetime-local"
                          className="min-w-[220px] border-0 bg-transparent text-[14px] font-semibold text-[#f8fafc] outline-none [color-scheme:dark]"
                          value={value}
                          onChange={(event) => setValue(event.target.value)}
                        />
                      </Box>
                    ))}
                    <DashboardButton onClick={() => handleShiftRange(-1)} active>
                      Prev 24h
                    </DashboardButton>
                    <DashboardButton onClick={() => handleShiftRange(1)} active>
                      Next 24h
                    </DashboardButton>
                    <DashboardButton onClick={handleApplyRange} active>
                      Apply
                    </DashboardButton>
                    <DashboardButton
                      onClick={() => setIsLiveMode((current) => !current)}
                      active={isLiveMode}
                      sx={isLiveMode ? LIVE_BUTTON_SX : {}}
                    >
                      Live
                    </DashboardButton>
                  </Box>

                  <Box className="flex flex-wrap items-center justify-end gap-3">
                    <Typography className="text-[13px] font-semibold text-[#8fb4ef]">Select engine</Typography>
                    {availableEngines.map((engineNumber) => (
                      <DashboardButton
                        key={engineNumber}
                        active={engineNumber === effectiveSelectedEngine}
                        onClick={() => setSelectedEngine(engineNumber)}
                      >
                        {buildEngineLabel(engineNumber)}
                      </DashboardButton>
                    ))}
                  </Box>
                </Box>
              </Box>
            </Box>

            {error ? (
              <Box className="w-full rounded-[12px] border border-[#7f1d1d] bg-[#450a0a66] !px-4 !py-3">
                <Typography className="text-[14px] text-[#fecaca]">{error}</Typography>
              </Box>
            ) : null}

            <Box className="w-full rounded-[12px] border border-[#334155] bg-[#0f172a] !p-4">
              <TimeSeriesLineChart
                chartData={chartData}
                series={chartSeries}
                rangeStartMs={chartRange.rangeStartMs}
                rangeEndMs={chartRange.rangeEndMs}
                mergeUpdates={isLiveMode}
                chartHeight={660}
                title={`${engineLabel} ${chartTitle}`}
                yAxes={yAxes}
                emptyMessage={
                  isLoading
                    ? `Loading load and ${subjectLabel} history...`
                    : `No load or ${subjectLabel} history returned for ${engineLabel} in the selected window.`
                }
              />
            </Box>
          </Box>
        </Box>
      </section>
    </PageLayout>
  );
};

TrendPage.propTypes = {
  fetchHistory: PropTypes.func.isRequired,
  series: PropTypes.arrayOf(
    PropTypes.shape({
      channelDescription: PropTypes.string.isRequired,
      dataKey: PropTypes.string.isRequired,
      name: PropTypes.string.isRequired,
      color: PropTypes.string,
      precision: PropTypes.number,
      yAxisIndex: PropTypes.number,
      defaultUnit: PropTypes.string,
      transformValue: PropTypes.func,
    })
  ).isRequired,
  chartTitle: PropTypes.string.isRequired,
  yAxes: PropTypes.array.isRequired,
  subjectLabel: PropTypes.string.isRequired,
};

export default TrendPage;
