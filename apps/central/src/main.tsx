import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import App from "./App";
import "./index.css";
import { SCHEMA_VERSION } from "./types/towzSchema";

console.info(`%c[TOWZ CENTRAL] SCHEMA_VERSION ${SCHEMA_VERSION} — Inicializando aplicación de operación...`, "color:#FF6B00;font-weight:bold;");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
