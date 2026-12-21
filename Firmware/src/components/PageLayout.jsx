import { Box } from "@mui/material";
import PropTypes from "prop-types";
import Header from "./Header";
import NavigationSidebar from "./NavigationSidebar";
import Footer from "./Footer";

/**
 * Shared frame of every HMI screen: header, sidebar, page content, footer.
 *
 * layout="fixed"  1080 px tall kiosk screen (live data pages)
 * layout="fluid"  grows with the content
 * layout="history"  charts share the space between the header and footer
 */
const LAYOUTS = {
  fixed: {
    outer: "h-[1080px] relative bg-[#101828] w-full overflow-hidden shrink-0 flex flex-col items-start leading-[normal] tracking-[normal] mq925:h-auto",
    main: "self-stretch h-[955px] overflow-hidden shrink-0 flex items-start [row-gap:20px] max-w-full mq1825:flex-wrap",
  },
  fluid: {
    outer: "min-h-screen relative bg-[#101828] w-full overflow-hidden shrink-0 flex flex-col items-start leading-[normal] tracking-[normal] mq925:h-auto",
    main: "self-stretch flex-1 overflow-hidden flex items-start [row-gap:20px] max-w-full mq1825:flex-wrap",
  },
  history: {
    outer: "h-dvh bg-[#101828] w-full flex flex-col leading-[normal] tracking-[normal]",
    main: "flex flex-1 min-h-0 !pb-2.5",
    sidebar: "!h-auto !mb-4 [&_.navigation-link]:!min-h-0",
  },
  admin: {
    outer: "min-h-screen bg-[#101828] w-full flex flex-col items-start",
    main: "self-stretch flex-1 flex items-start max-w-full mq1825:flex-wrap",
  },
};

const PageLayout = ({
  layout = "fluid",
  modbusConnected = null,
  lastUpdated = null,
  pollIntervalMs = null,
  showFooterStatus = true,
  children,
}) => {
  const classes = LAYOUTS[layout] ?? LAYOUTS.fluid;
  return (
    <Box className={classes.outer}>
      <Header modbusConnected={modbusConnected} />
      <main className={classes.main}>
        <NavigationSidebar className={classes.sidebar} />
        {children}
      </main>
      {showFooterStatus ? (
        <Footer lastUpdated={lastUpdated} pollIntervalMs={pollIntervalMs} />
      ) : (
        <Footer />
      )}
    </Box>
  );
};

PageLayout.propTypes = {
  layout: PropTypes.oneOf(Object.keys(LAYOUTS)),
  modbusConnected: PropTypes.bool,
  lastUpdated: PropTypes.oneOfType([PropTypes.instanceOf(Date), PropTypes.string]),
  pollIntervalMs: PropTypes.number,
  showFooterStatus: PropTypes.bool,
  children: PropTypes.node,
};

export default PageLayout;
