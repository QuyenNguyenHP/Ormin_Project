import { Box } from "@mui/material";
import { NavLink } from "react-router-dom";
import PropTypes from "prop-types";
import { routes } from "../routes";

const DEFAULT_ACCENT = "#51A2FF";
const ACTIVE_ICON_FILTER = "brightness(0) invert(1)";
const IDLE_ICON_FILTER =
  "brightness(0) saturate(100%) invert(69%) sepia(8%) saturate(319%) hue-rotate(176deg) brightness(93%) contrast(87%)";

// Items share the free height of the sidebar (flex-1) so every touch target is
// as tall as the screen allows: ~90 px with 9 items, never below 56 px.
const navItemClass = ({ isActive }) =>
  `navigation-link group self-stretch flex-1 min-h-14 max-h-24 flex items-center !px-4 box-border gap-3 rounded-[10px] text-[#99A1AF] no-underline border border-solid transition-all duration-300 cursor-pointer select-none ${
    isActive ? "bg-[#155dfc] text-[#fff] border-transparent" : "border-[#2c3a4f] bg-[#1a2433]"
  }`;

/** Sidebar menu generated from src/routes.jsx (entries with a `label`). */
const NavigationSidebar = ({ className = "" }) => (
  <section
    className={`h-[916px] w-[222px] overflow-hidden rounded-[10px] shadow-[0px_10px_15px_-3px_rgba(0,_0,_0,_0.1),_0px_4px_6px_-4px_rgba(0,_0,_0,_0.1)] bg-[#1e2939] border-[#364153] border-solid border-[1px] box-border flex flex-col items-start text-left text-xs text-[#99a1af] font-[Roboto] shrink-0 !mt-4 !ml-4 mq925:h-auto ${className}`}
  >
    <Box className="w-[222px] h-[49px] border-[#364153] border-solid border-b-[1px] box-border flex flex-col items-start !pt-4 !pb-px !pl-4 !pr-4">
      <Box className="self-stretch h-4 flex items-start">
        <div className="flex-1 relative tracking-[0.6px] leading-4 uppercase font-semibold">
          Navigation
        </div>
      </Box>
    </Box>

    <Box className="w-[222px] flex-1 overflow-hidden flex flex-col items-stretch gap-1.5 !p-2 box-border text-[15px]">
      {routes
        .filter((route) => route.label)
        .map((route) => (
          <NavLink
            key={route.path}
            to={route.path}
            end={route.path === "/"}
            className={navItemClass}
            style={({ isActive }) => ({
              borderLeft: isActive ? `4px solid ${route.accent ?? DEFAULT_ACCENT}` : undefined,
              background: isActive ? "#155DFC" : undefined,
              borderRadius: isActive ? "10px" : undefined,
            })}
          >
            {({ isActive }) => (
              <>
                <img
                  className="h-6 w-6 shrink-0 relative transition-all duration-300"
                  alt=""
                  src={route.icon}
                  style={{ filter: isActive ? ACTIVE_ICON_FILTER : IDLE_ICON_FILTER }}
                />
                <Box className="flex-1 flex items-center">
                  <div className="flex-1 relative leading-5 font-medium">{route.label}</div>
                </Box>
              </>
            )}
          </NavLink>
        ))}
    </Box>
  </section>
);

NavigationSidebar.propTypes = {
  className: PropTypes.string,
};

export default NavigationSidebar;
