import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type { AdminLoginStep1Out } from "@shared/types/models";

// ─── module mocks (hoisted) ─────────────────────────────────────────────────

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

const mockNavigate = vi.fn();
vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual<typeof import("react-router-dom")>("react-router-dom");
  return { ...actual, useNavigate: () => mockNavigate };
});

const mockRefresh = vi.fn().mockResolvedValue(undefined);
vi.mock("@providers/AuthProvider", () => ({
  useAuth: () => ({
    user: null,
    loading: false,
    refresh: mockRefresh,
    logout: vi.fn(),
    setUser: vi.fn(),
  }),
}));

const mockPost = vi.fn();
const mockMapBackendError = vi.fn((..._args: unknown[]) => "mapped-error");
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: { post: (...args: unknown[]) => mockPost(...args) },
    mapBackendError: (...args: unknown[]) => mockMapBackendError(...args),
  };
});

import { endpoints } from "@api";
import { LoginPage } from "./LoginPage";

// ─── helpers ─────────────────────────────────────────────────────────────────

function renderLoginPage() {
  return render(
    <MemoryRouter initialEntries={["/login"]}>
      <LoginPage />
    </MemoryRouter>,
  );
}

async function fillStep1(email = "admin@aeino.ir", password = "Sup3rSecret!") {
  await userEvent.type(screen.getByLabelText("auth.email"), email);
  await userEvent.type(screen.getByLabelText("auth.password"), password);
}

async function advanceToStep2(overrides: Partial<AdminLoginStep1Out> = {}) {
  mockPost.mockResolvedValueOnce({
    status: "totp_required",
    pre_auth_token: "PRE-TOKEN-123",
    requires_password_change: false,
    requires_totp_enroll: false,
    ...overrides,
  } satisfies AdminLoginStep1Out);

  await fillStep1();
  await userEvent.click(screen.getByRole("button", { name: "auth.submit" }));
  await waitFor(() => expect(screen.getByLabelText("auth.totpCode")).toBeInTheDocument());
}

// ─── tests ───────────────────────────────────────────────────────────────────

describe("LoginPage", () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockRefresh.mockReset().mockResolvedValue(undefined);
    mockPost.mockReset();
    mockMapBackendError.mockReset().mockReturnValue("mapped-error");
  });

  it("renders the password step first, with the TOTP step hidden", () => {
    renderLoginPage();

    expect(screen.getByLabelText("auth.email")).toBeInTheDocument();
    expect(screen.getByLabelText("auth.password")).toBeInTheDocument();
    expect(screen.queryByLabelText("auth.totpCode")).not.toBeInTheDocument();
  });

  it("submits credentials and advances to the TOTP step on success", async () => {
    renderLoginPage();
    await advanceToStep2();

    expect(mockPost).toHaveBeenCalledWith(endpoints.auth.loginStep1, {
      email: "admin@aeino.ir",
      password: "Sup3rSecret!",
    });
    expect(screen.getByText("auth.totpSubtitle")).toBeInTheDocument();
    expect(screen.getByLabelText("auth.totpCode")).toBeEnabled();
    expect(screen.getByRole("button", { name: "auth.totpSubmit" })).toBeEnabled();
  });

  it("shows a mapped error and stays on the password step when credentials are rejected", async () => {
    mockPost.mockRejectedValueOnce(new Error("bad credentials"));
    renderLoginPage();
    await fillStep1();
    await userEvent.click(screen.getByRole("button", { name: "auth.submit" }));

    await waitFor(() => expect(screen.getByText("mapped-error")).toBeInTheDocument());
    expect(screen.getByLabelText("auth.email")).toBeInTheDocument();
    expect(screen.queryByLabelText("auth.totpCode")).not.toBeInTheDocument();
  });

  it("starts self-enrollment (QR + recovery codes) when the account has no TOTP yet", async () => {
    renderLoginPage();

    mockPost.mockResolvedValueOnce({
      status: "totp_enroll_required",
      pre_auth_token: "PRE-TOKEN-123",
      requires_password_change: false,
      requires_totp_enroll: true,
    } satisfies AdminLoginStep1Out);
    mockPost.mockResolvedValueOnce({
      secret: "JBSWY3DPEHPK3PXP",
      provisioning_uri: "otpauth://totp/Aeino:admin@aeino.ir?secret=JBSWY3DPEHPK3PXP",
      recovery_codes: ["AAAA-1111", "BBBB-2222"],
    });

    await fillStep1();
    await userEvent.click(screen.getByRole("button", { name: "auth.submit" }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenLastCalledWith(endpoints.auth.loginTotpEnrollStart, {
        pre_auth_token: "PRE-TOKEN-123",
      }),
    );
    expect(screen.getByText("auth.totpEnrollIntro")).toBeInTheDocument();
    expect(screen.getByText("JBSWY3DPEHPK3PXP")).toBeInTheDocument();
    expect(screen.getByText("AAAA-1111")).toBeInTheDocument();
    expect(screen.getByLabelText("auth.totpCode")).toBeEnabled();
    expect(screen.getByRole("button", { name: "auth.totpEnrollSubmit" })).toBeEnabled();
  });

  it("falls back to the contact-admin notice when starting enrollment itself fails", async () => {
    renderLoginPage();

    mockPost.mockResolvedValueOnce({
      status: "totp_enroll_required",
      pre_auth_token: "PRE-TOKEN-123",
      requires_password_change: false,
      requires_totp_enroll: true,
    } satisfies AdminLoginStep1Out);
    mockPost.mockRejectedValueOnce(new Error("preauth expired"));

    await fillStep1();
    await userEvent.click(screen.getByRole("button", { name: "auth.submit" }));

    await waitFor(() => expect(screen.getByText("auth.totpEnrollRequired")).toBeInTheDocument());
    expect(screen.queryByLabelText("auth.totpCode")).not.toBeInTheDocument();
  });

  it("submits the enrollment code, refreshes the session, and navigates to the dashboard root", async () => {
    renderLoginPage();

    mockPost.mockResolvedValueOnce({
      status: "totp_enroll_required",
      pre_auth_token: "PRE-TOKEN-123",
      requires_password_change: false,
      requires_totp_enroll: true,
    } satisfies AdminLoginStep1Out);
    mockPost.mockResolvedValueOnce({
      secret: "JBSWY3DPEHPK3PXP",
      provisioning_uri: "otpauth://totp/Aeino:admin@aeino.ir?secret=JBSWY3DPEHPK3PXP",
      recovery_codes: ["AAAA-1111"],
    });
    await fillStep1();
    await userEvent.click(screen.getByRole("button", { name: "auth.submit" }));
    await waitFor(() => expect(screen.getByLabelText("auth.totpCode")).toBeInTheDocument());

    mockPost.mockResolvedValueOnce({
      id: 1,
      email: "admin@aeino.ir",
      full_name: "Admin",
      role: "admin",
    });
    await userEvent.type(screen.getByLabelText("auth.totpCode"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "auth.totpEnrollSubmit" }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenLastCalledWith(endpoints.auth.loginTotpEnrollFinish, {
        pre_auth_token: "PRE-TOKEN-123",
        code: "123456",
      }),
    );
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith("/", { replace: true }));
    expect(mockRefresh).toHaveBeenCalledTimes(1);
  });

  it("submits the TOTP code, refreshes the session, and navigates to the dashboard root", async () => {
    renderLoginPage();
    await advanceToStep2();

    mockPost.mockResolvedValueOnce({
      id: 1,
      email: "admin@aeino.ir",
      full_name: "Admin",
      role: "admin",
    });
    await userEvent.type(screen.getByLabelText("auth.totpCode"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "auth.totpSubmit" }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenLastCalledWith(endpoints.auth.loginStep2, {
        pre_auth_token: "PRE-TOKEN-123",
        code: "123456",
      }),
    );
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith("/", { replace: true }));
    expect(mockRefresh).toHaveBeenCalledTimes(1);
  });

  it("shows a mapped error and does not navigate when TOTP verification fails", async () => {
    renderLoginPage();
    await advanceToStep2();

    mockPost.mockRejectedValueOnce(new Error("bad totp code"));
    await userEvent.type(screen.getByLabelText("auth.totpCode"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "auth.totpSubmit" }));

    await waitFor(() => expect(screen.getByText("mapped-error")).toBeInTheDocument());
    expect(mockNavigate).not.toHaveBeenCalled();
    expect(mockRefresh).not.toHaveBeenCalled();
    expect(screen.getByLabelText("auth.totpCode")).toBeInTheDocument();
  });

  it("does not call the API when the TOTP code fails the minimum-length rule", async () => {
    renderLoginPage();
    await advanceToStep2();
    mockPost.mockClear();

    await userEvent.type(screen.getByLabelText("auth.totpCode"), "123");
    await userEvent.click(screen.getByRole("button", { name: "auth.totpSubmit" }));

    await waitFor(() =>
      expect(screen.queryByText("auth.totpEnrollRequired")).not.toBeInTheDocument(),
    );
    expect(mockPost).not.toHaveBeenCalled();
    expect(mockNavigate).not.toHaveBeenCalled();
  });

  it("returns to the password step when the back button is clicked", async () => {
    renderLoginPage();
    await advanceToStep2();

    await userEvent.click(screen.getByRole("button", { name: "auth.back" }));

    expect(screen.getByLabelText("auth.email")).toBeInTheDocument();
    expect(screen.queryByLabelText("auth.totpCode")).not.toBeInTheDocument();
  });
});
