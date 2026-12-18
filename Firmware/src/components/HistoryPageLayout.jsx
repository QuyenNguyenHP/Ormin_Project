import { Box } from "@mui/material";
import PropTypes from "prop-types";
import PageLayout from "./PageLayout";

const HistoryPageLayout = ({ children, modbusConnected, lastUpdated, pollIntervalMs }) => (
  <PageLayout
    layout="fluid"
    modbusConnected={modbusConnected}
    lastUpdated={lastUpdated}
    pollIntervalMs={pollIntervalMs}
  >
    <section className="h-[948px] min-w-0 flex-1 overflow-hidden !p-4 box-border text-left text-[#f8fafc] font-[Roboto]">
      <Box className="relative h-full overflow-auto rounded-[10px] bg-[#1e2939] border-[#364153] border-solid border-[1px] box-border !p-6">
        {children}
      </Box>
    </section>
  </PageLayout>
);

HistoryPageLayout.propTypes = {
  children: PropTypes.node.isRequired,
  modbusConnected: PropTypes.bool,
  lastUpdated: PropTypes.instanceOf(Date),
  pollIntervalMs: PropTypes.number,
};

export default HistoryPageLayout;
