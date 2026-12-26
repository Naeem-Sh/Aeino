// antd v5 renders its static APIs (message.*, notification.*, Modal.confirm) through
// rc-util's legacy `ReactDOM.render`, which React 19 removed — so every static call
// silently does nothing. This patch rewires them onto `createRoot` via antd's
// `unstableSetRender`. Must be imported before any antd usage.
// Prefer `App.useApp()` in new code: it also inherits ConfigProvider (RTL/theme/locale).
import "@ant-design/v5-patch-for-react-19";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./admin/App";
import "./index.css";

const root = document.getElementById("root");
if (!root) throw new Error("#root not found");

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
