import { lazy } from "react";

/**
 * Every HMI screen in one place.
 *
 * To add a page: create it in src/pages, then add one entry here.
 * The router, the sidebar menu and the browser tab title all read this list.
 *
 * - path        URL of the page
 * - label       text in the sidebar (omit `label` to hide it from the menu)
 * - icon        file in /public used as the sidebar icon
 * - accent      colour of the active-item bar in the sidebar
 * - title       browser tab title
 * - description <meta name="description"> for the page
 */
const Overview = lazy(() => import("./pages/Overview"));
const Engine = lazy(() => import("./pages/Engine"));
const EngineStatus = lazy(() => import("./pages/EngineStatus"));
const DeviceStatus = lazy(() => import("./pages/DeviceStatus"));
const PAndID = lazy(() => import("./pages/PAndID"));
const PressureTrend = lazy(() => import("./pages/PressureTrend"));
const ExhTempTrend = lazy(() => import("./pages/ExhTempTrend"));
const Consumption = lazy(() => import("./pages/DOConsumption"));
const Admin = lazy(() => import("./pages/Admin"));

export const routes = [
  {
    path: "/",
    element: <Overview />,
    label: "Overview",
    icon: "/overview.svg",
    title: "Overview | P&ID",
    description: "System overview page.",
  },
  {
    path: "/engine",
    element: <Engine />,
    label: "Engine",
    icon: "/engine.svg",
    title: "Engine",
    description: "Engine monitoring page.",
  },
  {
    path: "/alarms",
    element: <EngineStatus />,
    label: "Engine Status",
    icon: "/alarm.svg",
    title: "Engine Status",
    description: "Engine status monitoring page.",
  },
  {
    path: "/device-status",
    element: <DeviceStatus />,
    label: "Device Status",
    icon: "/device-status.svg",
    title: "Device Status",
    description: "Status of every pump, fan, heater and switch reported by the PLC.",
    aliases: ["/device-status-1"],
  },
  {
    path: "/pid",
    element: <PAndID />,
    label: "P&ID",
    icon: "/P&ID.svg",
    title: "P&ID",
    description: "P&ID diagram screen.",
  },
  {
    path: "/pressure_trend",
    element: <PressureTrend />,
    label: "Pressure Trend",
    icon: "/pressure_trend.svg",
    title: "Pressure Trend",
    description: "Pressure trend page with load comparison.",
  },
  {
    path: "/exh_temp_trend",
    element: <ExhTempTrend />,
    label: "Exh TempTrend",
    icon: "/Exhaust.svg",
    accent: "#ff5151",
    title: "Exh TempTrend",
    description: "Exhaust temperature trend page with load comparison.",
  },
  {
    path: "/consumption",
    element: <Consumption />,
    label: "Fuel Consumption",
    icon: "/fuel-consumption.svg",
    title: "Fuel Consumption",
    description: "D.O and H.O consumption history and flow comparison page.",
    aliases: ["/fo-consumption", "/do-consumption", "/ho-consumption"],
  },
  {
    path: "/admin",
    element: <Admin />,
    label: "Administration",
    icon: "/administration.svg",
    title: "Administration | ORMIN-ORMECO",
    description: "Modbus administration settings.",
  },
];

export const findRoute = (pathname) =>
  routes.find((route) => route.path === pathname || route.aliases?.includes(pathname)) ?? routes[0];
