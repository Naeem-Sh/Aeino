import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

function Probe() {
  const location = useLocation();
  const navigate = useNavigate();
  return (
    <div>
      <span data-testid="search">{location.search}</span>
      <button onClick={() => navigate("/join")}>go</button>
    </div>
  );
}

async function renderAt(search: string) {
  vi.resetModules();
  window.history.replaceState({}, "", `/${search}`);
  const { default: ContentPreviewRouteSync } = await import("./ContentPreviewRouteSync");
  return render(
    <MemoryRouter initialEntries={[`/${search}`]}>
      <ContentPreviewRouteSync />
      <Routes>
        <Route path="/" element={<Probe />} />
        <Route path="/join" element={<Probe />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("ContentPreviewRouteSync", () => {
  beforeEach(() => {
    window.history.replaceState({}, "", "/");
  });

  it("leaves an ordinary visit untouched", async () => {
    await renderAt("");
    expect(screen.getByTestId("search").textContent).toBe("");
  });

  it("puts the preview params back after an in-frame navigation", async () => {
    // Without this the URL stops describing the preview, so a reload — or
    // "open in new tab" — comes back as an ordinary visit and hits the very
    // gates preview mode exists to relax.
    const { getByText, getByTestId } = await renderAt(
      "?__contentEdit=1&__contentParent=https%3A%2F%2Fadmin.aeino.ir",
    );
    getByText("go").click();
    await vi.waitFor(() => {
      const params = new URLSearchParams(getByTestId("search").textContent ?? "");
      expect(params.get("__contentEdit")).toBe("1");
      expect(params.get("__contentParent")).toBe("https://admin.aeino.ir");
    });
  });
});
