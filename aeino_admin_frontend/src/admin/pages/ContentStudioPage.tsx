import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Drawer,
  Empty,
  Input,
  Menu,
  Segmented,
  Space,
  Tag,
  Typography,
  message,
} from "antd";
import { EditOutlined, EyeOutlined, UnorderedListOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type {
  CeremonyPreviewSampleList,
  SiteContentItem,
  SiteContentList,
} from "@shared/types/models";

const { Text, Paragraph } = Typography;

// Public preview origin for the live shadow iframe. Configurable per environment;
// in dev the public app runs on :5176, in prod it is the non-admin domain.
function previewBase(): string {
  const env = import.meta.env.VITE_PUBLIC_BASE_URL as string | undefined;
  if (env) return env.replace(/\/$/, "");
  const { protocol, hostname, host } = window.location;
  if (hostname === "localhost" || hostname === "127.0.0.1") return "http://localhost:5176";
  return `${protocol}//${host.replace(/^admin\./, "")}`;
}

// Pages whose route carries no parameter — framed as-is.
const STATIC_ROUTES: Record<string, string> = {
  landing: "/",
  login: "/login",
  otp: "/verify",
  join: "/join",
  privacy: "/privacy-policy",
  gift_result: "/gift/result?status=paid&type=festive",
};

// Pages addressed by a ceremony short code. The code is not invented here and
// is no longer typed from memory: it comes from a real published ceremony
// (GET host-ceremonies/preview-samples), so the framed page renders the same
// data a guest would see.
//
// `ceremony_confirm` is not a route of its own — the confirmation card renders
// on the ceremony page, which is exactly where its copy has to be read in
// context, so both pages frame the same URL.
const CEREMONY_ROUTES: Record<string, (code: string) => string> = {
  ceremony: (code) => `/ceremony/${code}`,
  ceremony_confirm: (code) => `/ceremony/${code}`,
  gift_form: (code) => `/gift/new/${code}`,
};

// Pages that only exist behind the dashboard's own login (`ProtectedRoute`
// without `allowContentPreview` — see aeino_frontend's App.tsx). Framing one
// here would just show the framed app's login redirect, not the page, no
// matter what path is typed — so unlike the "no dedicated route" case below,
// a manual-path box would be actively misleading, not merely unnecessary.
// `gift_receipt` (dashboard `/gifts/receipt`) is the only one today; its
// content stays fully editable, just from "list" mode only, per the seed
// registry's note on the `gift_receipt` rows.
const DASHBOARD_ONLY_PAGES = new Set(["gift_receipt"]);

// How long to wait for the framed public app's "ready" handshake before calling
// the preview blocked. Generous on purpose: the overlay only announces itself
// after GET /api/content/site resolves, so this covers the frame load plus one
// API round-trip on a slow connection. A blocked frame never reports an error to
// the parent — a load event still fires for the browser's own error page — so
// this timeout is the only signal we get, and a silent empty box is the exact
// symptom it exists to explain.
const PREVIEW_READY_TIMEOUT_MS = 8000;

// Which side of the framing contract refused. Both have to be satisfied, and
// the two failures look identical (an empty box) without this distinction:
//   "admin"  — this document's own CSP has no `frame-src` for the public origin,
//              so the browser never even issues the request. Reported to us as a
//              `securitypolicyviolation` event, so we can name it precisely.
//   "public" — the public vhost's `frame-ancestors` (or `X-Frame-Options`)
//              refused the embed. That violation is reported inside the frame,
//              never to the parent, so the handshake timeout is our only signal.
type BlockedSide = "admin" | "public";

export default function ContentStudioPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const iframeRef = useRef<HTMLIFrameElement | null>(null);

  const [page, setPage] = useState<string>("landing");
  const [mode, setMode] = useState<"shadow" | "list">("shadow");
  const [editing, setEditing] = useState<SiteContentItem | null>(null);
  const [draft, setDraft] = useState("");
  const [customPath, setCustomPath] = useState("");
  const [frameState, setFrameState] = useState<"loading" | "ready" | "blocked">("loading");
  const [blockedSide, setBlockedSide] = useState<BlockedSide>("public");

  // The one origin this panel is allowed to talk to, and the one the admin
  // vhost must name in `frame-src`. Derived once so the postMessage guard, the
  // CSP-violation matcher and the operator-facing snippet can never disagree.
  const previewOrigin = useMemo(() => new URL(previewBase()).origin, []);

  const q = useQuery({
    queryKey: ["content", "list"],
    queryFn: () => api.get<SiteContentList>(endpoints.content.list),
  });

  // Preview targets for the parameterised pages. Fetched once for the panel —
  // switching pages must not cost a round-trip, and the set changes only when
  // a host publishes a ceremony.
  const samplesQ = useQuery({
    queryKey: ["hostCeremonies", "previewSamples"],
    queryFn: () => api.get<CeremonyPreviewSampleList>(endpoints.hostCeremonies.previewSamples),
    staleTime: 5 * 60_000,
  });

  const samples = useMemo(() => samplesQ.data?.items ?? [], [samplesQ.data]);
  // The Studio no longer offers a picker — it always previews *the* active
  // ceremony. "Active" means `status === "published"`: a draft has no
  // short_code yet (so never reaches this list) and a closed/archived one
  // would render the "gifts are closed" notice instead of the page being
  // edited. The list is ranked published-first (see the backend's preview-
  // samples query), so checking the first entries is enough — a published
  // ceremony, if one exists, is never buried behind non-published ones.
  const activeCeremony = useMemo(
    () => samples.find((s) => s.status === "published"),
    [samples],
  );
  const activeCode = activeCeremony?.short_code ?? "";

  const byKey = useMemo(() => {
    const m = new Map<string, SiteContentItem>();
    for (const it of q.data?.items ?? []) m.set(it.key, it);
    return m;
  }, [q.data]);

  const pageItems = useMemo(
    () => (q.data?.items ?? []).filter((it) => it.page === page),
    [q.data, page],
  );

  const openEditor = useCallback(
    (key: string) => {
      const it = byKey.get(key);
      if (!it) return;
      setEditing(it);
      setDraft(it.value_fa);
    },
    [byKey],
  );

  // Bridge: the public overlay posts the clicked content key back to us, and
  // announces itself once mounted — that handshake is also our only proof the
  // frame actually rendered the public app rather than being refused.
  useEffect(() => {
    // Only the public origin we framed may drive this panel. A window-level
    // message listener is reachable by any page holding a handle to this one,
    // so without this check an outside page could force the editor open on a
    // key of its choosing, or fake the ready handshake to suppress the
    // diagnostic below.
    function onMessage(e: MessageEvent) {
      if (e.origin !== previewOrigin) return;
      if (e.data?.type === "aeino:content:ready") {
        setFrameState("ready");
        return;
      }
      if (e.data?.type === "aeino:content:select" && typeof e.data.key === "string") {
        openEditor(e.data.key);
      }
    }
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [openEditor, previewOrigin]);

  const updateMut = useMutation({
    mutationFn: (vars: { key: string; value_fa: string }) =>
      api.patch(endpoints.content.update, vars),
    onSuccess: () => {
      message.success(t("contentStudio.saved"));
      void qc.invalidateQueries({ queryKey: ["content", "list"] });
      setEditing(null);
      // Tell the live iframe to re-pull so the edit shows immediately.
      iframeRef.current?.contentWindow?.postMessage({ type: "aeino:content:refresh" }, "*");
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const pageLabel = useCallback((p: string) => t(`contentStudio.pages.${p}`, p), [t]);

  // Does this page need a ceremony to exist before it can be framed at all?
  const needsCeremony = page in CEREMONY_ROUTES;
  // Does this page live only behind the dashboard's login, so no path — typed
  // or otherwise — will ever render it inside the frame?
  const isDashboardOnly = DASHBOARD_ONLY_PAGES.has(page);

  const previewPath = useMemo(() => {
    // No path — typed or derived — ever renders a dashboard-only page here;
    // see DASHBOARD_ONLY_PAGES.
    if (DASHBOARD_ONLY_PAGES.has(page)) return null;
    const typed = customPath.trim();
    if (typed) return typed;
    const build = CEREMONY_ROUTES[page];
    if (build) return activeCode ? build(activeCode) : null;
    return STATIC_ROUTES[page] ?? null;
  }, [page, customPath, activeCode]);

  const iframeSrc = useMemo(() => {
    const path = previewPath;
    if (!path) return null;
    const sep = path.includes("?") ? "&" : "?";
    // __contentParent tells the framed page which origin to address, so it
    // stops posting to "*" and ignores messages from anything else.
    const parent = encodeURIComponent(window.location.origin);
    return `${previewBase()}${path}${sep}__contentEdit=1&__contentParent=${parent}`;
  }, [previewPath]);

  // Re-arm the handshake watchdog whenever a new page is framed, and listen for
  // this document's own CSP refusing the embed. The watchdog alone cannot tell
  // the two vhosts apart — it fires 8s later saying only "no handshake" — while
  // a `securitypolicyviolation` on `frame-src` names the admin side immediately.
  // `default-src` appears here too: when the admin vhost never set `frame-src`,
  // the browser falls back to `default-src` and reports that as the violated
  // directive, which is exactly the case an operator reads as "but I already
  // allowed the admin domain on the public site".
  useEffect(() => {
    if (mode !== "shadow" || !iframeSrc) return;
    setFrameState("loading");
    setBlockedSide("public");

    function onViolation(e: SecurityPolicyViolationEvent) {
      if (!e.blockedURI.startsWith(previewOrigin)) return;
      // Older engines only populate `violatedDirective`, and populate it with
      // the whole directive (name + value) — take the name.
      const directive = (e.effectiveDirective || e.violatedDirective || "").split(" ")[0];
      if (directive !== "frame-src" && directive !== "default-src") return;
      setBlockedSide("admin");
      setFrameState((s) => (s === "ready" ? s : "blocked"));
    }
    document.addEventListener("securitypolicyviolation", onViolation);

    const timer = window.setTimeout(() => {
      setFrameState((s) => (s === "ready" ? s : "blocked"));
    }, PREVIEW_READY_TIMEOUT_MS);
    return () => {
      document.removeEventListener("securitypolicyviolation", onViolation);
      window.clearTimeout(timer);
    };
  }, [iframeSrc, mode, previewOrigin]);

  const pages = q.data?.pages ?? [];

  return (
    <Card
      title={t("contentStudio.title")}
      extra={
        <Segmented
          value={mode}
          onChange={(v) => setMode(v as "shadow" | "list")}
          options={[
            { label: t("contentStudio.shadow"), value: "shadow", icon: <EyeOutlined /> },
            { label: t("contentStudio.list"), value: "list", icon: <UnorderedListOutlined /> },
          ]}
        />
      }
    >
      <Paragraph type="secondary">{t("contentStudio.intro")}</Paragraph>
      <div style={{ display: "flex", gap: 16, minHeight: 520 }}>
        {/* page nav */}
        <div style={{ width: 200, flexShrink: 0 }}>
          <Menu
            mode="inline"
            selectedKeys={[page]}
            onClick={({ key }) => {
              setPage(key);
              setCustomPath("");
            }}
            items={pages.map((p) => ({
              key: p,
              label: (
                <Space size={4}>
                  {pageLabel(p)}
                  <Tag>{(q.data?.items ?? []).filter((it) => it.page === p).length}</Tag>
                </Space>
              ),
            }))}
          />
        </div>

        {/* main */}
        <div style={{ flex: 1, minWidth: 0 }}>
          {mode === "shadow" ? (
            iframeSrc ? (
              <Space direction="vertical" style={{ width: "100%" }}>
                {/* Which real ceremony is being framed — read-only, since the
                    Studio always picks the active one itself now rather than
                    letting an operator choose among every ceremony. Shown
                    only where the page actually takes a code. */}
                {needsCeremony && !customPath.trim() && activeCeremony && (
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {t("contentStudio.previewCeremony")}: {activeCeremony.display_name} —{" "}
                    {activeCeremony.short_code}
                  </Text>
                )}
                {frameState === "blocked" && (
                  <Alert
                    type="warning"
                    showIcon
                    message={t("contentStudio.previewBlocked")}
                    description={
                      <Space direction="vertical" size={4} style={{ width: "100%" }}>
                        <Text>
                          {blockedSide === "admin"
                            ? t("contentStudio.previewBlockedByAdmin")
                            : t("contentStudio.previewBlockedDesc")}
                        </Text>

                        {/* Both halves, always — an operator who set only one
                            reads the single-header version as "already done". */}
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          {t("contentStudio.cspOnAdmin", { host: window.location.host })}
                        </Text>
                        <Text
                          code
                          // Explicit text: Antd only infers the copy payload from
                          // `children` when it is a single string, and these are
                          // interpolated nodes.
                          copyable={{ text: `Content-Security-Policy: frame-src ${previewOrigin}` }}
                          style={{ fontSize: 12 }}
                        >
                          Content-Security-Policy: frame-src {previewOrigin}
                        </Text>

                        <Text type="secondary" style={{ fontSize: 12 }}>
                          {t("contentStudio.cspOnPublic", { host: new URL(previewOrigin).host })}
                        </Text>
                        <Text
                          code
                          copyable={{
                            text: `Content-Security-Policy: frame-ancestors ${window.location.origin}`,
                          }}
                          style={{ fontSize: 12 }}
                        >
                          Content-Security-Policy: frame-ancestors {window.location.origin}
                        </Text>

                        <Text type="secondary" style={{ fontSize: 12 }}>
                          {t("contentStudio.cspMergeWarning")}
                        </Text>
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          {t("contentStudio.previewOrigin")}: {previewBase()}
                        </Text>
                        <Space wrap>
                          <Button
                            size="small"
                            href={iframeSrc}
                            target="_blank"
                            rel="noreferrer noopener"
                          >
                            {t("contentStudio.openInNewTab")}
                          </Button>
                          <Button size="small" type="primary" onClick={() => setMode("list")}>
                            {t("contentStudio.switchToList")}
                          </Button>
                        </Space>
                      </Space>
                    }
                  />
                )}
                <div style={{ height: 640, border: "1px solid #eee", borderRadius: 8 }}>
                  <iframe
                    ref={iframeRef}
                    src={iframeSrc}
                    title="shadow"
                    style={{ width: "100%", height: "100%", border: 0, borderRadius: 8 }}
                  />
                </div>
              </Space>
            ) : (
              <Space direction="vertical" style={{ width: "100%" }}>
                <Alert
                  type="info"
                  showIcon
                  message={
                    isDashboardOnly
                      ? t("contentStudio.dashboardOnly")
                      : needsCeremony
                      ? samplesQ.isError
                        ? t("contentStudio.previewSamplesFailed")
                        : t("contentStudio.noCeremonyYet")
                      : t("contentStudio.needsPath")
                  }
                  description={
                    <Space direction="vertical" size={4} style={{ width: "100%" }}>
                      <Text>
                        {/* "nothing is published yet" and "the list did not
                            load" look identical from an empty array — saying
                            the wrong one sends the operator hunting for a
                            ceremony that is in fact right there. */}
                        {isDashboardOnly
                          ? t("contentStudio.dashboardOnlyDesc")
                          : needsCeremony
                          ? samplesQ.isError
                            ? mapBackendError(samplesQ.error, t)
                            : t("contentStudio.noCeremonyYetDesc")
                          : t("contentStudio.needsPathDesc")}
                      </Text>
                      <Button size="small" type="primary" onClick={() => setMode("list")}>
                        {t("contentStudio.switchToList")}
                      </Button>
                    </Space>
                  }
                />
                {/* Dashboard-only pages get no path box: any path here still
                    resolves behind the dashboard's login, so typing one would
                    promise a preview the frame can never deliver. */}
                {!isDashboardOnly && (
                  <Input
                    placeholder="/ceremony/ABC123"
                    value={customPath}
                    onChange={(e) => setCustomPath(e.target.value)}
                    addonBefore={previewBase()}
                  />
                )}
              </Space>
            )
          ) : (
            <ContentList items={pageItems} onEdit={(it) => openEditor(it.key)} t={t} />
          )}
        </div>
      </div>

      <Drawer
        title={editing ? editing.label_fa || editing.key : ""}
        open={!!editing}
        onClose={() => setEditing(null)}
        width={460}
        extra={
          <Button
            type="primary"
            loading={updateMut.isPending}
            disabled={!draft.trim() || draft === editing?.value_fa}
            onClick={() => editing && updateMut.mutate({ key: editing.key, value_fa: draft })}
          >
            {t("common.save")}
          </Button>
        }
      >
        {editing && (
          <Space direction="vertical" style={{ width: "100%" }} size="middle">
            <Space wrap>
              <Tag color="blue">{pageLabel(editing.page)}</Tag>
              <Tag>{editing.section}</Tag>
              <Tag color={editing.context === "modal" ? "purple" : "default"}>
                {t(`contentStudio.context.${editing.context}`, editing.context)}
              </Tag>
              {editing.is_shared && <Tag color="gold">{t("contentStudio.sharedTag")}</Tag>}
            </Space>
            <Text type="secondary" copyable style={{ fontSize: 12 }}>
              {editing.key}
            </Text>
            <Input.TextArea
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              autoSize={{ minRows: 3, maxRows: 12 }}
              dir="rtl"
            />
          </Space>
        )}
      </Drawer>
    </Card>
  );
}

function ContentList({
  items,
  onEdit,
  t,
}: {
  items: SiteContentItem[];
  onEdit: (it: SiteContentItem) => void;
  t: (k: string) => string;
}) {
  if (!items.length) return <Empty description={t("contentStudio.empty")} />;
  // group by section
  const groups = new Map<string, SiteContentItem[]>();
  for (const it of items) {
    const g = groups.get(it.section) ?? [];
    g.push(it);
    groups.set(it.section, g);
  }
  return (
    <Space direction="vertical" style={{ width: "100%" }} size="large">
      {[...groups.entries()].map(([section, rows]) => (
        <div key={section}>
          <Text strong type="secondary">
            {section}
          </Text>
          <Space direction="vertical" style={{ width: "100%", marginTop: 8 }}>
            {rows.map((it) => (
              <Card key={it.key} size="small" styles={{ body: { padding: 12 } }}>
                <div style={{ display: "flex", gap: 12, alignItems: "flex-start" }}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <Paragraph style={{ margin: 0 }} ellipsis={{ rows: 2 }}>
                      {it.value_fa}
                    </Paragraph>
                    <Text type="secondary" style={{ fontSize: 11 }}>
                      {it.key}
                    </Text>
                  </div>
                  {it.context === "modal" && <Tag color="purple">modal</Tag>}
                  <Button size="small" icon={<EditOutlined />} onClick={() => onEdit(it)}>
                    {t("common.edit")}
                  </Button>
                </div>
              </Card>
            ))}
          </Space>
        </div>
      ))}
    </Space>
  );
}
