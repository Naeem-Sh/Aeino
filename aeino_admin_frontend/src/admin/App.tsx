import { ConfigProvider, App as AntdApp } from "antd";
import faIR from "antd/locale/fa_IR";
import { QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, useRoutes } from "react-router-dom";

import { adminTheme } from "@shared/theme";
import { queryClient } from "@shared/queryClient";
import { AuthProvider } from "@providers/AuthProvider";
import { routes } from "./routes";
import "@shared/i18n";

function RoutesRenderer() {
  return useRoutes(routes);
}

export function App() {
  return (
    <ConfigProvider direction="rtl" locale={faIR} theme={adminTheme}>
      <AntdApp>
        <QueryClientProvider client={queryClient}>
          <BrowserRouter>
            <AuthProvider>
              <RoutesRenderer />
            </AuthProvider>
          </BrowserRouter>
        </QueryClientProvider>
      </AntdApp>
    </ConfigProvider>
  );
}
