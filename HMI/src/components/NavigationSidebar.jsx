import { Box } from "@mui/material";
import { NavLink } from "react-router-dom";
import PropTypes from "prop-types";
import { routes } from "../routes";

const DEFAULT_ACCENT = "#51A2FF";
const ACTIVE_ICON_FILTER = "brightness(0) invert(1)";
const IDLE_ICON_FILTER =
  "brightness(0) saturate(100%) invert(69%) sepia(8%) saturate(319%) hue-rotate(176deg) brightness(93%) contrast(87%)";

const navItemClass = ({ isActive }) =>
  `navigation-link group self-stretch h-12 flex items-center !pt-3 !pb-3 !pl-4 !pr-4 box-border gap-3 text-[#99A1AF] no-underline border border-transparent transition-all duration-300 cursor-pointer ${
    isActive ? "bg-[#155dfc] text-[#fff]" : ""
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

    <Box className="w-[222px] flex-1 overflow-hidden flex flex-col items-start !pt-2 !pb-0 !pl-0 !pr-0 box-border text-sm">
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
                  className="h-5 w-5 relative transition-all duration-300"
                  alt=""
                  src={route.icon}
                  style={{ filter: isActive ? ACTIVE_ICON_FILTER : IDLE_ICON_FILTER }}
                />
                <Box className="min-h-5 flex-1 flex items-start">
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
