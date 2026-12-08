import { useEffect, useRef, useState } from "react";
import { fetchModbusStatus } from "../services/api";

/**
 * Run `task` now and then every `intervalMs` while `enabled`.
 * A slow request is never started twice at the same time, and the timer
 * stops when the component unmounts. `task` receives `isActive()` so it
 * can skip state updates after unmount.
 */
export const usePolling = (task, intervalMs, { enabled = true, immediate = true } = {}) => {
  const taskRef = useRef(task);
  taskRef.current = task;

  useEffect(() => {
    if (!enabled || !intervalMs) {
      return undefined;
    }
    let active = true;
    let running = false;
    const isActive = () => active;
    const run = async () => {
      if (!active || running) {
        return;
      }
      running = true;
      try {
        await taskRef.current(isActive);
      } finally {
        running = false;
      }
    };
    if (immediate) {
      run();
    }
    const intervalId = window.setInterval(run, intervalMs);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [enabled, immediate, intervalMs]);
};

/** PLC connectivity for the header badge: null = checking, true/false afterwards. */
export const useModbusStatus = (intervalMs = 6000) => {
  const [connected, setConnected] = useState(null);
  usePolling(async (isActive) => {
    try {
      const status = await fetchModbusStatus();
      if (isActive()) setConnected(Boolean(status?.connected));
    } catch {
      if (isActive()) setConnected(false);
    }
  }, intervalMs);
  return connected;
};

export default usePolling;
