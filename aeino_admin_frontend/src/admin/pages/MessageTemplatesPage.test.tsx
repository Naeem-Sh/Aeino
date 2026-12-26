import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntdApp, ConfigProvider } from "antd";
import { describe, it, expect, vi, beforeEach } from "vitest";

import type { CeremonyType, MessageTemplate, PlaceholderCatalogue } from "@shared/types/models";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      opts ? `${key}::${JSON.stringify(opts)}` : key,
  }),
}));

const mockGet = vi.fn();
const mockPost = vi.fn();
vi.mock("@api", async () => {
  const actual = await vi.importActual<typeof import("@api")>("@api");
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
    },
    mapBackendError: () => "mapped-error",
  };
});

import { endpoints } from "@api";
import MessageTemplatesPage from "./MessageTemplatesPage";

// ─── fixtures ────────────────────────────────────────────────────────────────

const smsTemplate: MessageTemplate = {
  id: 1,
  ceremony_type_id: null,
  trigger_code: "gift_paid.payer",
  body_fa: "متن پیامک",
  is_active: true,
  notes: null,
  updated_at: "2026-08-01T10:00:00Z",
};

const inAppTemplate: MessageTemplate = {
  ...smsTemplate,
  id: 2,
  trigger_code: "ceremony.registration_start.host",
  body_fa: "متن داخل سامانه",
};

const catalogue: PlaceholderCatalogue = {
  placeholders: [],
  triggers: ["gift_paid.payer", "ceremony.registration_start.host"],
  trigger_docs: [
    {
      code: "gift_paid.payer",
      channel: "sms",
      recipient: "پرداخت‌کننده هدیه",
      when: "بلافاصله پس از تأیید موفق پرداخت هدیه توسط درگاه.",
    },
    {
      code: "ceremony.registration_start.host",
      channel: "in_app",
      recipient: "میزبان، داخل خودِ سامانه",
      when: "پیامک نیست. متنی است که در گام نخست ثبت مراسم نمایش داده می‌شود.",
    },
  ],
};

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <ConfigProvider>
      <AntdApp>
        <QueryClientProvider client={qc}>
          <MessageTemplatesPage />
        </QueryClientProvider>
      </AntdApp>
    </ConfigProvider>,
  );
}

/**
 * The open trigger dropdown, as its own query scope.
 *
 * Screen-level queries cannot express "offered in the dropdown" here. By text,
 * the table behind the modal renders the same trigger labels; by
 * `role="option"`, rc-select only mirrors the *active* option into its hidden
 * a11y listbox, so whether a given option is findable depends on which one the
 * keyboard cursor happens to sit on. Scoping to the rendered dropdown asks the
 * question directly.
 */
function triggerDropdown() {
  const el = document.querySelector(".ant-select-dropdown");
  if (!el) throw new Error("the trigger dropdown is not open");
  return within(el as HTMLElement);
}

const ceremonyTypes: CeremonyType[] = [
  { id: 7, code: "wedding", name_fa: "عروسی" },
  { id: 9, code: "funeral", name_fa: "ترحیم" },
];

const funeralTemplate: MessageTemplate = {
  ...smsTemplate,
  id: 3,
  ceremony_type_id: 9,
  body_fa: "یادبود شما در مراسم «{ceremony_title}» ثبت شد.",
};

beforeEach(() => {
  mockGet.mockReset();
  mockPost.mockReset();
  mockPost.mockResolvedValue({ rendered: "", variables_used: {}, ceremony_type_code: null });
  mockGet.mockImplementation((url: string) => {
    if (url === endpoints.messageTemplates.list) {
      return Promise.resolve({ items: [smsTemplate, inAppTemplate] });
    }
    if (url === endpoints.messageTemplates.placeholders) return Promise.resolve(catalogue);
    if (url === endpoints.messageTemplates.ceremonyTypes) return Promise.resolve(ceremonyTypes);
    return Promise.resolve(null);
  });
});

describe("MessageTemplatesPage — trigger hints", () => {
  it("says when each message is sent, beside the template it belongs to", async () => {
    renderPage();
    expect(
      await screen.findByText("بلافاصله پس از تأیید موفق پرداخت هدیه توسط درگاه."),
    ).toBeInTheDocument();
  });

  it("names the recipient", async () => {
    renderPage();
    await waitFor(() =>
      expect(
        screen.getByText(/messageTemplates.hintRecipient.*پرداخت‌کننده هدیه/),
      ).toBeInTheDocument(),
    );
  });

  it("marks the bodies that are not SMS at all", async () => {
    // `ceremony.registration_start.host` has no dispatch site — it is rendered
    // in the app. An author who assumes SMS writes 70-character copy for what
    // is actually a page banner, and nothing else in the panel would say so.
    renderPage();
    expect(await screen.findByText(/messageTemplates\.channel\.sms/)).toBeInTheDocument();

    await userEvent.click(screen.getByText("messageTemplates.tabInApp"));
    expect(await screen.findByText(/messageTemplates\.channel\.in_app/)).toBeInTheDocument();
  });

  it("shows no hint for a trigger the catalogue does not document", async () => {
    // Visibly incomplete beats a confident guess: the row still renders, just
    // without a "when".
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.messageTemplates.list) {
        return Promise.resolve({ items: [smsTemplate] });
      }
      if (url === endpoints.messageTemplates.placeholders) {
        return Promise.resolve({ ...catalogue, trigger_docs: [] });
      }
      if (url === endpoints.messageTemplates.ceremonyTypes) return Promise.resolve([]);
      return Promise.resolve(null);
    });
    renderPage();
    await screen.findByText("gift_paid.payer");
    expect(screen.queryByText(/messageTemplates\.channel\.sms/)).not.toBeInTheDocument();
  });
});

describe("MessageTemplatesPage — SMS / in-app split", () => {
  // One body that dispatches to a phone *and* renders on the ceremony page.
  const dualTemplate: MessageTemplate = {
    ...smsTemplate,
    id: 4,
    trigger_code: "ceremony.published.host",
    body_fa: "متن دوکاناله",
  };

  const catalogueWithDual: PlaceholderCatalogue = {
    ...catalogue,
    triggers: [...catalogue.triggers, "ceremony.published.host"],
    trigger_docs: [
      ...catalogue.trigger_docs,
      {
        code: "ceremony.published.host",
        channel: "sms_in_app",
        recipient: "میزبان مراسم",
        when: "پس از تأیید پرداخت کارمزد ثبت.",
      },
    ],
  };

  function mockList(items: MessageTemplate[], cat: PlaceholderCatalogue = catalogueWithDual) {
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.messageTemplates.list) return Promise.resolve({ items });
      if (url === endpoints.messageTemplates.placeholders) return Promise.resolve(cat);
      if (url === endpoints.messageTemplates.ceremonyTypes) return Promise.resolve(ceremonyTypes);
      return Promise.resolve(null);
    });
  }

  it("opens on SMS and keeps in-app bodies out of it", async () => {
    // The whole point of the split: the panel is read as "these are the texts
    // that cost money per 70 characters", and a page banner in that list is
    // what made someone write SMS-length copy for it.
    mockList([smsTemplate, inAppTemplate]);
    renderPage();

    expect(await screen.findByText("متن پیامک")).toBeInTheDocument();
    expect(screen.queryByText("متن داخل سامانه")).not.toBeInTheDocument();
  });

  it("shows in-app bodies, and only those, on the other tab", async () => {
    mockList([smsTemplate, inAppTemplate]);
    renderPage();
    await screen.findByText("متن پیامک");

    await userEvent.click(screen.getByText("messageTemplates.tabInApp"));

    expect(await screen.findByText("متن داخل سامانه")).toBeInTheDocument();
    expect(screen.queryByText("متن پیامک")).not.toBeInTheDocument();
  });

  it("shows a dual-channel body under both tabs", async () => {
    // `ceremony.published.host` is one row serving both surfaces. Filing it
    // under one tab would hide the copy an admin is reviewing on the other.
    mockList([dualTemplate]);
    renderPage();

    expect(await screen.findByText("متن دوکاناله")).toBeInTheDocument();

    await userEvent.click(screen.getByText("messageTemplates.tabInApp"));
    expect(await screen.findByText("متن دوکاناله")).toBeInTheDocument();
  });

  it("shows a trigger the catalogue does not document under both tabs", async () => {
    // Unknown channel means we cannot file it. Showing it twice is recoverable;
    // dropping it from both tabs makes an editable body unreachable.
    mockList([smsTemplate], { ...catalogueWithDual, trigger_docs: [] });
    renderPage();

    expect(await screen.findByText("متن پیامک")).toBeInTheDocument();

    await userEvent.click(screen.getByText("messageTemplates.tabInApp"));
    expect(await screen.findByText("متن پیامک")).toBeInTheDocument();
  });

  it("offers only the open tab's triggers on the create form", async () => {
    mockList([smsTemplate, inAppTemplate]);
    renderPage();
    await screen.findByText("متن پیامک");

    await userEvent.click(screen.getByText("messageTemplates.tabInApp"));
    await userEvent.click(screen.getByRole("button", { name: /messageTemplates\.createNew/ }));
    await userEvent.click(await screen.findByLabelText("messageTemplates.triggerCode"));

    await waitFor(() =>
      expect(
        triggerDropdown().getByText(/messageTemplates\.trigger\.ceremony\.registration_start\.host/),
      ).toBeInTheDocument(),
    );
    expect(
      triggerDropdown().queryByText(/messageTemplates\.trigger\.gift_paid\.payer/),
    ).not.toBeInTheDocument();
  });
});

describe("MessageTemplatesPage — the create form offers the whole catalogue", () => {
  const catalogueWithInvitation: PlaceholderCatalogue = {
    ...catalogue,
    triggers: [...catalogue.triggers, "invitation.guest"],
    trigger_docs: [
      ...catalogue.trigger_docs,
      {
        code: "invitation.guest",
        channel: "sms",
        recipient: "مهمانانِ فهرست دعوت‌نامه — نه میزبان",
        when: "پس از آنکه میزبان متن را تأیید و هزینهٔ ارسال را پرداخت کند.",
      },
    ],
  };

  function mockCatalogue(cat: PlaceholderCatalogue) {
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.messageTemplates.list) return Promise.resolve({ items: [smsTemplate] });
      if (url === endpoints.messageTemplates.placeholders) return Promise.resolve(cat);
      if (url === endpoints.messageTemplates.ceremonyTypes) return Promise.resolve(ceremonyTypes);
      return Promise.resolve(null);
    });
  }

  async function openTriggerDropdown() {
    await screen.findByText("متن پیامک");
    await userEvent.click(screen.getByRole("button", { name: /messageTemplates\.createNew/ }));
    await userEvent.click(await screen.findByLabelText("messageTemplates.triggerCode"));
  }

  it("offers the guest invitation", async () => {
    // The regression this guards: the backend has always accepted
    // `invitation.guest`, but the dropdown was the intersection of the
    // catalogue with a hand-written group list that never named it — so the one
    // message Aeino sends in bulk was the one no operator could write.
    mockCatalogue(catalogueWithInvitation);
    renderPage();
    await openTriggerDropdown();

    await waitFor(() =>
      expect(
        triggerDropdown().getByText(/messageTemplates\.trigger\.invitation\.guest/),
      ).toBeInTheDocument(),
    );
  });

  it("offers a catalogue trigger that belongs to no group", async () => {
    // The durable half of the same fix: a trigger the backend ships tomorrow is
    // offered under "other" the day it lands, rather than waiting for this file.
    mockCatalogue({
      ...catalogue,
      triggers: [...catalogue.triggers, "some.future.trigger"],
    });
    renderPage();
    await openTriggerDropdown();

    await waitFor(() =>
      expect(triggerDropdown().getByText("messageTemplates.triggerGroupOther")).toBeInTheDocument(),
    );
    // Undocumented, so its label falls back to rendering its own code.
    expect(triggerDropdown().getByText(/some\.future\.trigger/)).toBeInTheDocument();
  });
});

describe("MessageTemplatesPage — preview sample data", () => {
  it("previews a scoped template against its own ceremony type", async () => {
    // The reported bug: a ترحیم template previewed with a wedding's names in it,
    // because the request never said which ceremony the sample data was for.
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.messageTemplates.list) {
        return Promise.resolve({ items: [funeralTemplate] });
      }
      if (url === endpoints.messageTemplates.placeholders) return Promise.resolve(catalogue);
      if (url === endpoints.messageTemplates.ceremonyTypes) return Promise.resolve(ceremonyTypes);
      return Promise.resolve(null);
    });
    renderPage();

    await userEvent.click(await screen.findByRole("button", { name: /messageTemplates\.preview/ }));

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(endpoints.messageTemplates.preview, {
        body_fa: funeralTemplate.body_fa,
        ceremony_type_id: 9,
      }),
    );
  });

  it("lets a global template be previewed as either ceremony type", async () => {
    // One body serves both types, so the admin has to be able to read it in
    // both tones — a wedding-only preview is how the mourning wording slips.
    mockGet.mockImplementation((url: string) => {
      if (url === endpoints.messageTemplates.list) return Promise.resolve({ items: [smsTemplate] });
      if (url === endpoints.messageTemplates.placeholders) return Promise.resolve(catalogue);
      if (url === endpoints.messageTemplates.ceremonyTypes) return Promise.resolve(ceremonyTypes);
      return Promise.resolve(null);
    });
    renderPage();

    await userEvent.click(await screen.findByRole("button", { name: /messageTemplates\.preview/ }));
    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(endpoints.messageTemplates.preview, {
        body_fa: smsTemplate.body_fa,
        ceremony_type_id: 7,
      }),
    );

    await userEvent.click(await screen.findByText("ترحیم"));

    await waitFor(() =>
      expect(mockPost).toHaveBeenLastCalledWith(endpoints.messageTemplates.preview, {
        body_fa: smsTemplate.body_fa,
        ceremony_type_id: 9,
      }),
    );
  });
});
