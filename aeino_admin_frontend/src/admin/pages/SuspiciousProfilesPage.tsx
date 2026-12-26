import { persianPagination } from "@shared/utils/pagination";
import { FitTableCard } from "@shared/components/FitTableCard";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert,
  Button,
  Card,
  Input,
  Modal,
  Radio,
  Segmented,
  Space,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import { HistoryOutlined, StopOutlined, WarningOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import { formatJalaliDateTime, formatNumber, formatRial } from "@shared/utils/format";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import type {
  SuspiciousProfileItem,
  SuspiciousProfileList,
  SuspiciousProfileStatus,
} from "@shared/types/models";

const { Title, Text, Paragraph } = Typography;
const { Search } = Input;

type StatusFilter = "open" | "dismissed" | "confirmed" | "all";

type ReviewDraft = {
  flag: SuspiciousProfileItem;
  verdict: "dismissed" | "confirmed";
  note: string;
  suspendUser: boolean;
};

export default function SuspiciousProfilesPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [modal, modalContextHolder] = Modal.useModal();

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("open");
  const [onlySuspended, setOnlySuspended] = useState(false);
  const [searchQ, setSearchQ] = useState("");
  const [page, setPage] = useState(1);
  const [draft, setDraft] = useState<ReviewDraft | null>(null);
  const pageSize = 20;

  const listQ = useQuery({
    queryKey: ["suspicious-profiles", statusFilter, onlySuspended, searchQ, page],
    queryFn: () =>
      api.get<SuspiciousProfileList>(endpoints.risk.suspiciousProfiles, {
        status: statusFilter === "all" ? undefined : statusFilter,
        only_suspended: onlySuspended || undefined,
        q: searchQ || undefined,
        page,
        page_size: pageSize,
      }),
  });

  const reviewMut = useMutation({
    mutationFn: (d: ReviewDraft) =>
      api.post<{ ok: boolean }>(
        endpoints.risk.reviewSuspiciousProfile,
        {
          status: d.verdict,
          note: d.note.trim() || null,
          suspend_user: d.verdict === "confirmed" && d.suspendUser,
        },
        { id: d.flag.id },
      ),
    onSuccess: () => {
      setDraft(null);
      void qc.invalidateQueries({ queryKey: ["suspicious-profiles"] });
      void qc.invalidateQueries({ queryKey: ["host-users"] });
      void modal.success({ title: t("suspiciousProfiles.reviewSuccess") });
    },
    onError: (err) => void modal.error({ title: mapBackendError(err, t) }),
  });

  const rows = useMemo(() => listQ.data?.items ?? [], [listQ.data]);
  const tableFilter = useTableFilter(rows);

  const colsDef = useMemo(
    (): ExportableColumn<SuspiciousProfileItem>[] => [
      {
        title: t("suspiciousProfiles.colProfile"),
        key: "profile",
        render: (_: unknown, r: SuspiciousProfileItem) => (
          <Space direction="vertical" size={0}>
            <Text strong>{r.full_name ?? t("suspiciousProfiles.noName")}</Text>
            <Text type="secondary" style={{ fontSize: 12 }}>
              {r.phone}
            </Text>
          </Space>
        ),
      },
      {
        title: t("suspiciousProfiles.colCeremony"),
        key: "ceremony",
        render: (_: unknown, r: SuspiciousProfileItem) => (
          <Space direction="vertical" size={0}>
            <Text>{r.ceremony_display_name ?? `#${r.ceremony_id}`}</Text>
            {r.ceremony_short_code && (
              <Text type="secondary" style={{ fontSize: 12 }}>
                <code>{r.ceremony_short_code}</code>
              </Text>
            )}
          </Space>
        ),
      },
      {
        title: t("suspiciousProfiles.colPaymentCount"),
        key: "payment_count",
        width: 140,
        render: (_: unknown, r: SuspiciousProfileItem) => {
          // Thresholds reach super_admin only; everyone else gets the colour
          // from whether the rule actually suspended the profile.
          const crossedSuspend =
            r.suspend_threshold != null
              ? r.payment_count >= r.suspend_threshold
              : r.auto_suspended_at != null;
          const tag = (
            <Tag color={crossedSuspend ? "red" : "orange"}>
              {t("suspiciousProfiles.paymentCountValue", {
                paymentCount: formatNumber(r.payment_count),
              })}
            </Tag>
          );
          if (r.report_threshold == null || r.suspend_threshold == null) return tag;
          return (
            <Tooltip
              title={t("suspiciousProfiles.thresholdHint", {
                reportThreshold: formatNumber(r.report_threshold),
                suspendThreshold: formatNumber(r.suspend_threshold),
              })}
            >
              {tag}
            </Tooltip>
          );
        },
      },
      {
        title: t("suspiciousProfiles.colTotal"),
        dataIndex: "total_paid_rial",
        width: 150,
        render: (v: number) => formatRial(v),
      },
      {
        title: t("suspiciousProfiles.colLastDetected"),
        dataIndex: "last_detected_at",
        width: 170,
        render: (v: string) => formatJalaliDateTime(v),
      },
      {
        title: t("suspiciousProfiles.colState"),
        key: "state",
        width: 190,
        render: (_: unknown, r: SuspiciousProfileItem) => (
          <Space direction="vertical" size={4}>
            <Tag color={statusTagColor(r.status)}>
              {t(`suspiciousProfiles.status.${r.status}`)}
            </Tag>
            {r.auto_suspended_at ? (
              <Tag color="red" icon={<StopOutlined />}>
                {t("suspiciousProfiles.autoSuspended")}
              </Tag>
            ) : r.user_suspended_at ? (
              <Tag color="volcano">{t("suspiciousProfiles.suspendedElsewhere")}</Tag>
            ) : null}
          </Space>
        ),
      },
      {
        title: t("suspiciousProfiles.colActions"),
        key: "actions",
        width: 220,
        render: (_: unknown, r: SuspiciousProfileItem) => (
          <Space>
            <Button
              size="small"
              icon={<HistoryOutlined />}
              onClick={() => navigate(`/support/user-journey?phone=${encodeURIComponent(r.phone)}`)}
            >
              {t("suspiciousProfiles.viewJourney")}
            </Button>
            {r.status === "open" && (
              <Button
                size="small"
                type="primary"
                onClick={() =>
                  setDraft({ flag: r, verdict: "dismissed", note: "", suspendUser: false })
                }
              >
                {t("suspiciousProfiles.review")}
              </Button>
            )}
          </Space>
        ),
      },
    ],
    [t, navigate],
  );

  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(colsDef, tableFilter, {
        export: { title: t("suspiciousProfiles.pageTitle") },
      }),
    [colsDef, tableFilter, t],
  );

  const openCount = listQ.data?.open_count ?? 0;

  return (
    <div className="fit-page">
      {modalContextHolder}
      <div>
        <Title level={3} style={{ marginBottom: 4 }}>
          <WarningOutlined /> {t("suspiciousProfiles.pageTitle")}
        </Title>
        <Paragraph type="secondary" style={{ marginBottom: 0 }}>
          {t("suspiciousProfiles.pageDesc")}
        </Paragraph>
      </div>

      {openCount > 0 && (
        <Alert
          type="warning"
          showIcon
          message={t("suspiciousProfiles.openBanner", { openCount: formatNumber(openCount) })}
        />
      )}

      {/* Filters live in their own card so the table card below can absorb the
          leftover height and scroll its rows internally. */}
      <Card>
        <Space wrap size="middle">
          <Segmented<StatusFilter>
            value={statusFilter}
            onChange={(v) => {
              setStatusFilter(v);
              setPage(1);
            }}
            options={[
              { label: t("suspiciousProfiles.status.open"), value: "open" },
              { label: t("suspiciousProfiles.status.confirmed"), value: "confirmed" },
              { label: t("suspiciousProfiles.status.dismissed"), value: "dismissed" },
              { label: t("suspiciousProfiles.filterAll"), value: "all" },
            ]}
          />
          <Space size="small">
            <Switch
              checked={onlySuspended}
              onChange={(v) => {
                setOnlySuspended(v);
                setPage(1);
              }}
            />
            <Text>{t("suspiciousProfiles.filterOnlySuspended")}</Text>
          </Space>
          <Search
            allowClear
            style={{ width: 260 }}
            placeholder={t("suspiciousProfiles.searchPlaceholder")}
            onSearch={(v) => {
              setSearchQ(v.trim());
              setPage(1);
            }}
          />
        </Space>

      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<SuspiciousProfileItem>
            rowKey="id"
            size="small"
            loading={listQ.isLoading}
            dataSource={tableFilter.filteredData}
            scroll={{ x: 1300, y: scrollY }}
            columns={columns}
            pagination={persianPagination({
              position: ["topLeft"],
              current: page,
              pageSize,
              total: listQ.data?.total ?? 0,
              onChange: setPage,
              showSizeChanger: false,
            })}
            expandable={{
              expandedRowRender: (r) => (
                <Space direction="vertical" size={2}>
                  <Text type="secondary">
                    {t("suspiciousProfiles.firstDetected")}:{" "}
                    {formatJalaliDateTime(r.first_detected_at)}
                  </Text>
                  {r.reviewed_at && (
                    <Text type="secondary">
                      {t("suspiciousProfiles.reviewedAt")}: {formatJalaliDateTime(r.reviewed_at)}
                    </Text>
                  )}
                  {r.review_note && (
                    <Text>
                      {t("suspiciousProfiles.reviewNote")}: {r.review_note}
                    </Text>
                  )}
                </Space>
              ),
              rowExpandable: (r) =>
                Boolean(r.review_note || r.reviewed_at || r.first_detected_at),
            }}
          />
        )}
      </FitTableCard>

      <Modal
        open={draft !== null}
        title={t("suspiciousProfiles.reviewTitle")}
        onCancel={() => setDraft(null)}
        onOk={() => draft && reviewMut.mutate(draft)}
        okText={t("suspiciousProfiles.reviewSubmit")}
        cancelText={t("common.cancel")}
        confirmLoading={reviewMut.isPending}
        destroyOnHidden
      >
        {draft && (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Alert
              type="info"
              message={t("suspiciousProfiles.reviewSubject", {
                name: draft.flag.full_name ?? draft.flag.phone,
                paymentCount: formatNumber(draft.flag.payment_count),
                ceremony: draft.flag.ceremony_display_name ?? `#${draft.flag.ceremony_id}`,
              })}
            />

            <Radio.Group
              value={draft.verdict}
              onChange={(e) =>
                setDraft({ ...draft, verdict: e.target.value as "dismissed" | "confirmed" })
              }
            >
              <Space direction="vertical">
                <Radio value="dismissed">{t("suspiciousProfiles.verdictDismiss")}</Radio>
                <Radio value="confirmed">{t("suspiciousProfiles.verdictConfirm")}</Radio>
              </Space>
            </Radio.Group>

            {draft.verdict === "confirmed" && !draft.flag.user_suspended_at && (
              <Space size="small">
                <Switch
                  checked={draft.suspendUser}
                  onChange={(v) => setDraft({ ...draft, suspendUser: v })}
                />
                <Text>{t("suspiciousProfiles.alsoSuspend")}</Text>
              </Space>
            )}

            <Input.TextArea
              rows={3}
              value={draft.note}
              onChange={(e) => setDraft({ ...draft, note: e.target.value })}
              placeholder={t("suspiciousProfiles.notePlaceholder")}
              maxLength={1000}
              showCount
            />

            {draft.flag.user_suspended_at && (
              <Alert type="warning" showIcon message={t("suspiciousProfiles.unsuspendHint")} />
            )}
          </Space>
        )}
      </Modal>
    </div>
  );
}

function statusTagColor(status: SuspiciousProfileStatus): string {
  if (status === "open") return "gold";
  if (status === "confirmed") return "red";
  return "default";
}
