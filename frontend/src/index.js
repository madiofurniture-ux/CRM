import React from "react";
import ReactDOM from "react-dom/client";
import "@/index.css";
import "@/skins.css";
import "@/polish.css";
import App from "@/App";
import { UI_THEME } from "@/lib/featureFlags";
import { paintSaved } from "@/lib/skin";

// The theme and the look kept in this browser are on <html> before the first paint, so the page never flashes
// another look while the profile loads (App.js keeps data-ui-theme set too).
document.documentElement.setAttribute("data-ui-theme", UI_THEME);
paintSaved();

const root = ReactDOM.createRoot(document.getElementById("root"));
root.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
