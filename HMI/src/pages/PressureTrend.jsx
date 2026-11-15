import TrendPage from "../components/TrendPage";
import { fetchPressureTrendHistory } from "../services/api";
import { barToMpa } from "../utils/trendData";

// Channels shown on the chart. `channelDescription` must match the history
// database; yAxisIndex 0 = pressure axis (left), 1 = load axis (right).
const SERIES = [
  {
    channelDescription: "Engine power",
    dataKey: "enginePower",
    name: "Engine Power",
    color: "#c57e22",
    precision: 2,
    yAxisIndex: 1,
    defaultUnit: "kW",
  },
  {
    channelDescription: "Fuel oil pressure",
    dataKey: "fuelOilPressure",
    name: "Fuel Oil Pressure",
    color: "#f97316",
    precision: 2,
    yAxisIndex: 0,
    defaultUnit: "MPa",
    transformValue: barToMpa,
  },
  {
    channelDescription: "Engine LO pressure",
    dataKey: "engineLoPressure",
    name: "Engine LO Pressure",
    color: "#38bdf8",
    precision: 2,
    yAxisIndex: 0,
    defaultUnit: "MPa",
    transformValue: barToMpa,
  },
  {
    channelDescription: "Intake air pressure",
    dataKey: "intakeAirPressure",
    name: "Intake Air Pressure",
    color: "#22c55e",
    precision: 2,
    yAxisIndex: 0,
    defaultUnit: "MPa",
    transformValue: barToMpa,
  },
  {
    channelDescription: "Cooler water pressure",
    dataKey: "coolerWaterPressure",
    name: "Cooler Water Pressure",
    color: "#e879f9",
    precision: 2,
    yAxisIndex: 0,
    defaultUnit: "MPa",
    transformValue: barToMpa,
  },
];

const Y_AXES = [
  { name: "Pressure (MPa)", position: "left" },
  { name: "Load (kW)", position: "right" },
];

const PressureTrend = () => (
  <TrendPage
    fetchHistory={fetchPressureTrendHistory}
    series={SERIES}
    chartTitle="Load and Pressure Trends"
    yAxes={Y_AXES}
    subjectLabel="pressure"
  />
);

export default PressureTrend;
