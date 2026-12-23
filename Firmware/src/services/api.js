/**
 * Every backend call goes through `requestJson`, so error handling and
 * query-string building live in one place.
 */

const buildQuery = (params = {}) => {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === "") {
      return;
    }
    (Array.isArray(value) ? value : [value])
      .filter((item) => item !== undefined && item !== null && item !== "")
      .forEach((item) => search.append(key, String(item)));
  });
  const text = search.toString();
  return text ? `?${text}` : "";
};

export const requestJson = async (path, { params, ...init } = {}) => {
  const response = await fetch(`${path}${buildQuery(params)}`, {
    credentials: "same-origin",
    ...init,
    headers: init.body ? { "Content-Type": "application/json", ...init.headers } : init.headers,
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const error = new Error(payload?.error || `${path} request failed with status ${response.status}`);
    error.status = response.status;
    throw error;
  }
  return payload;
};

const positive = (value) => (Number.isFinite(value) && value > 0 ? value : undefined);

/** Live page data from Modbus, e.g. fetchPagePayload("engine"). */
export const fetchPagePayload = (pageName) => requestJson(`/api/${pageName}`);

export const fetchModbusStatus = () => requestJson("/api/modbus-status");

export const fetchDebugModbusSnapshot = () => requestJson("/api/debug/modbus-snapshot");

const fetchHistory = (path, { engine, windowMinutes, startTime, endTime, channelDescriptions } = {}) =>
  requestJson(path, {
    params: {
      engine: positive(engine),
      windowMinutes: positive(windowMinutes),
      startTime,
      endTime,
      channelDescription: Array.isArray(channelDescriptions)
        ? channelDescriptions.filter((item) => typeof item === "string" && item)
        : undefined,
    },
  });

export const fetchDOConsumptionHistory = (options) => fetchHistory("/api/do-consumption", options);
export const fetchHOConsumptionHistory = (options) => fetchHistory("/api/ho-consumption", options);
export const fetchFOConsumptionHistory = (options) => fetchHistory("/api/fo-consumption", options);
export const fetchPressureTrendHistory = (options) => fetchHistory("/api/pressure_trend", options);
export const fetchExhTempTrendHistory = (options) => fetchHistory("/api/exh_temp_trend", options);

export const fetchDailyFuelConsumption = ({ startDay, endDay } = {}) =>
  requestJson("/api/fuel-consumption/daily", {
    params: startDay && endDay ? { startDay, endDay } : {},
  });
