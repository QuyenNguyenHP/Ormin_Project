import { useEffect, useRef, useState } from "react";
import PageLayout from "../components/PageLayout";
import { Box } from "@mui/material";
import { usePolledPagePayload } from "../hooks/usePolledPagePayload";
import {
  buildPIDMonitorDataFromPagePayload,
  updatePIDMonitorElements,
} from "../utils/PIDMonitor";

const PAndID = () => {
  const svgObjectRef = useRef(null);
  const { payload, error, lastUpdated, pollIntervalMs } = usePolledPagePayload("pid");
  const [monitorData, setMonitorData] = useState(null);
  const modbusConnected = error ? false : payload ? true : null;
  const svgResetKey = modbusConnected === false ? "monitor-base" : "monitor-live";

  useEffect(() => {
    if (!payload) {
      if (error) {
        console.error("Failed to load PID monitor data:", error);
        setMonitorData(null);
      }
      return;
    }

    setMonitorData(buildPIDMonitorDataFromPagePayload(payload));
  }, [error, payload]);

  useEffect(() => {
    const svgDocument = svgObjectRef.current?.contentDocument;
    updatePIDMonitorElements(svgDocument, monitorData);
  }, [monitorData]);

  const handleSvgLoad = () => {
    const svgDocument = svgObjectRef.current?.contentDocument;

    if (modbusConnected === false) return;

    updatePIDMonitorElements(svgDocument, monitorData);
  };

  return (
    <PageLayout
      layout="fixed"
      modbusConnected={modbusConnected}
      lastUpdated={lastUpdated}
      pollIntervalMs={pollIntervalMs}
    >
      <section className="h-[948px] w-[1696px] overflow-hidden shrink-0 flex items-start !p-4 box-border gap-4 max-w-full text-center text-xs text-[#ff0909] font-[Roboto] mq925:h-auto">
        <Box className="h-[916px] flex-1 overflow-hidden rounded-[10px] bg-[#1e2939] border-[#364153] border-solid border-[1px] box-border overflow-hidden flex flex-col items-start !pt-[15px] !pb-0 !pl-4 !pr-4 max-w-full shrink-0 mq925:h-auto">
          <Box className="relative self-stretch flex-1 w-full overflow-hidden rounded-[10px] bg-transparent">
            <Box className="relative h-full w-full overflow-hidden rounded-[4px] border border-[#364153] bg-transparent">
              <img
                className="absolute inset-0 h-full w-full object-contain"
                alt="P&ID background"
                src="/P&IDbackgroundv4.png"
              />
              <object
                key={svgResetKey}
                ref={svgObjectRef}
                aria-label="Monitor items overlay"
                className="absolute inset-0 h-full w-full"
                data="/Monitor_item_v4.svg"
                onLoad={handleSvgLoad}
                type="image/svg+xml"
              >
                <img
                  className="h-full w-full object-contain"
                  alt="Monitor items overlay"
                  src="/Monitor_item_v4.svg"
                />
              </object>
            </Box>
          </Box>
        </Box>
      </section>
    </PageLayout>
  );
};

export default PAndID;
