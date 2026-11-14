import TrendPage from "../components/TrendPage";
import { fetchExhTempTrendHistory } from "../services/api";

// Channels shown on the chart. `channelDescription` must match the history
// database; yAxisIndex 0 = temperature axis (left), 1 = load axis (right).
const SERIES = [
  {
    channelDescription: "Engine Power",
    dataKey: "enginePower",
    name: "Engine Power",
    color: "#c52222",
    precision: 2,
    yAxisIndex: 1,
    defaultUnit: "kW",
  },
  {
    channelDescription: "T/C Outlet Temp",
    dataKey: "tcOutletTemp",
    name: "T/C Outlet Temp",
    color: "#f97316",
    precision: 1,
    yAxisIndex: 0,
    defaultUnit: "C",
  },
  {
    channelDescription: "Cyl 1 Exhaust Temp",
    dataKey: "cyl1ExhaustTemp",
    name: "Cyl 1 Exhaust Temp",
    color: "#38bdf8",
    precision: 1,
    yAxisIndex: 0,
    defaultUnit: "C",
  },
  {
    channelDescription: "Cyl 2 Exhaust Temp",
    dataKey: "cyl2ExhaustTemp",
    name: "Cyl 2 Exhaust Temp",
    color: "#22c55e",
    precision: 1,
    yAxisIndex: 0,
    defaultUnit: "C",
  },
  {
    channelDescription: "Cyl 3 Exhaust Temp",
    dataKey: "cyl3ExhaustTemp",
    name: "Cyl 3 Exhaust Temp",
    color: "#e879f9",
    precision: 1,
    yAxisIndex: 0,
    defaultUnit: "C",
  },
  {
    channelDescription: "Cyl 4 Exhaust Temp",
    dataKey: "cyl4ExhaustTemp",
    name: "Cyl 4 Exhaust Temp",
    color: "#facc15",
    precision: 1,
    yAxisIndex: 0,
    defaultUnit: "C",
  },
  {
    channelDescription: "Cyl 5 Exhaust Temp",
    dataKey: "cyl5ExhaustTemp",
    name: "Cyl 5 Exhaust Temp",
    color: "#fb7185",
    precision: 1,
    yAxisIndex: 0,
    defaultUnit: "C",
  },
  {
    channelDescription: "Cyl 6 Exhaust Temp",
    dataKey: "cyl6ExhaustTemp",
    name: "Cyl 6 Exhaust Temp",
    color: "#60a5fa",
    precision: 1,
    yAxisIndex: 0,
    defaultUnit: "C",
  },
  {
    channelDescription: "T/C Inlet Temp",
    dataKey: "tcInletTemp",
    name: "T/C Inlet Temp",
    color: "#34d399",
    precision: 1,
    yAxisIndex: 0,
    defaultUnit: "C",
  },
];

const Y_AXES = [
  { name: "Temperature (C)", position: "left" },
  { name: "Load (kW)", position: "right" },
];

const ExhTempTrend = () => (
  <TrendPage
    fetchHistory={fetchExhTempTrendHistory}
    series={SERIES}
    chartTitle="Load and Exhaust Temperature Trends"
    yAxes={Y_AXES}
    subjectLabel="exhaust temperature"
  />
);

export default ExhTempTrend;
