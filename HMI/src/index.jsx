import { createRoot } from "react-dom/client";
import App from "./App";
import { BrowserRouter } from "react-router-dom";
import {
  CssBaseline,
  ThemeProvider,
  createTheme,
  StyledEngineProvider,
} from "@mui/material";

import "@fontsource/roboto/400.css";
import "@fontsource/roboto/400-italic.css";
import "@fontsource/roboto/500.css";
import "@fontsource/roboto/700.css";
import "./global.css";
import { installTouchKioskGuards } from "./utils/touchKiosk";

installTouchKioskGuards();

// Kiosk touch screen: no ripple animation and no MUI transitions, so every tap
// responds immediately (MUI already skips hover colours on touch-only screens).
const muiTheme = createTheme({
  typography: {
    fontFamily: '"Roboto", sans-serif',
  },
  transitions: {
    create: () => "none",
  },
  components: {
    MuiButtonBase: {
      defaultProps: { disableRipple: true, disableTouchRipple: true },
    },
  },
});

const container = document.getElementById("root");

const root = createRoot(container);
root.render(
  <BrowserRouter>
    <StyledEngineProvider injectFirst>
      <ThemeProvider theme={muiTheme}>
        <CssBaseline />
        <App />
      </ThemeProvider>
    </StyledEngineProvider>
  </BrowserRouter>
);
