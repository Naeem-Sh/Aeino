import { useMemo } from "react";
import {
  Alert,
  Button,
  Drawer,
  Empty,
  Form,
  Input,
  Space,
  Spin,
  Tag,
  Timeline,
  Typography,
  message,
} from "antd";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import { formatJalaliDateTime } from "@shared/utils/format";
import type { CeremonyReportItem, CeremonyReportListOut } from "@shared/types/models";

const { Text, Paragraph } = Typography;

const STATUS_COLOR: Record<CeremonyReportItem["status"], string> = {
  new: "error",
  reviewing: "processing",
  resolved: "success",
  rejected: "default",
};

/** Terminal verdicts — a report in one of these takes no further action. */
const CLOSED: ReadonlySet<string> = new Set(["resolved", "rejected"]);

interface Props {
  ceremonyId: number | null;
  ceremonyName?: string;
  onClose: () => void;
}

/**
 * The reports a guest filed against one ceremony, and the verdict on each.
 *
 * Read-then-decide, in that order: the description is the whole substance of a
 * report, so it is rendered in full rather than truncated into a table cell —
 * an operator deciding whether to suspend someone's national ID should not be
 * doing it from an ellipsis.
 */
export function CeremonyReportsDrawer({ ceremonyId, ceremonyName, onClose }: Props) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [msg, contextHolder] = message.useMessage();
  const [form] = Form.useForm<{ note?: string }>();

  const reportsQ = useQuery({
    queryKey: ["host-ceremonies", "reports", ceremonyId],
    queryFn: () =>
      api.get<CeremonyReportListOut>(endpoints.hostCeremonies.reports, {
        ceremony_id: ceremonyId,
      }),
    enabled: ceremonyId !== null,
    staleTime: 0,
  });

  const reviewMut = useMutation({
    mutationFn: (vars: { id: number; status: "reviewing" | "resolved" | "rejected" }) =>
      api.post(
        endpoints.hostCeremonies.reviewReport,
        { status: vars.status, note: form.getFieldValue("note") || null },
        { id: vars.id },
      ),
    onSuccess: () => {
      msg.success(t("ceremonyReports.reviewSuccess"));
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["host-ceremonies", "reports", ceremonyId] });
      // The row's alarm marker and the sidebar badge both come off the list
      // query, so a verdict has to refresh it or the alarm stays lit.
      qc.invalidateQueries({ queryKey: ["host-ceremonies", "list"] });
    },
    onError: (err) => msg.error(mapBackendError(err, t)),
  });

  const items = useMemo(() => reportsQ.data?.items ?? [], [reportsQ.data]);

  return (
    <Drawer
      title={
        ceremonyName
          ? `${t("ceremonyReports.title")} — ${ceremonyName}`
          : t("ceremonyReports.title")
      }
      open={ceremonyId !== null}
      onClose={onClose}
      width={720}
      destroyOnClose
    >
      {contextHolder}

      {reportsQ.isLoading && (
        <div style={{ textAlign: "center", padding: 48 }}>
          <Spin size="large" />
        </div>
      )}

      {reportsQ.data && items.length === 0 && (
        <Empty description={t("ceremonyReports.empty")} />
      )}

      {items.length > 0 && (
        <Space direction="vertical" size="large" style={{ width: "100%" }}>
          <Alert
            type="info"
            showIcon
            message={t("ceremonyReports.openCount", { count: reportsQ.data?.open_count ?? 0 })}
            description={t("ceremonyReports.hint")}
          />

          <Form form={form} layout="vertical">
            <Form.Item name="note" label={t("ceremonyReports.noteLabel")}>
              <Input.TextArea rows={2} maxLength={2000} placeholder={t("ceremonyReports.notePlaceholder")} />
            </Form.Item>
          </Form>

          <Timeline
            items={items.map((r) => ({
              color: CLOSED.has(r.status) ? "gray" : "red",
              children: (
                <Space direction="vertical" size={4} style={{ width: "100%" }}>
                  <Space wrap>
                    <Tag color={STATUS_COLOR[r.status]}>
                      {t(`ceremonyReports.statuses.${r.status}`, { defaultValue: r.status })}
                    </Tag>
                    <Text type="secondary">{formatJalaliDateTime(r.created_at)}</Text>
                    <Text type="secondary" style={{ direction: "ltr", unicodeBidi: "embed" }}>
                      {r.reporter_phone}
                    </Text>
                    {r.reporter_name && <Text type="secondary">{r.reporter_name}</Text>}
                    {r.reporter_user_id === null && (
                      <Tag>{t("ceremonyReports.guestReporter")}</Tag>
                    )}
                  </Space>

                  <Paragraph style={{ marginBottom: 0, whiteSpace: "pre-wrap" }}>
                    {r.description}
                  </Paragraph>

                  {r.admin_note && (
                    <Text type="secondary">
                      {t("ceremonyReports.adminNote")}: {r.admin_note}
                    </Text>
                  )}

                  {!CLOSED.has(r.status) && (
                    <Space>
                      {r.status === "new" && (
                        <Button
                          size="small"
                          loading={reviewMut.isPending}
                          onClick={() => reviewMut.mutate({ id: r.id, status: "reviewing" })}
                        >
                          {t("ceremonyReports.markReviewing")}
                        </Button>
                      )}
                      <Button
                        size="small"
                        type="primary"
                        loading={reviewMut.isPending}
                        onClick={() => reviewMut.mutate({ id: r.id, status: "resolved" })}
                      >
                        {t("ceremonyReports.markResolved")}
                      </Button>
                      <Button
                        size="small"
                        danger
                        loading={reviewMut.isPending}
                        onClick={() => reviewMut.mutate({ id: r.id, status: "rejected" })}
                      >
                        {t("ceremonyReports.markRejected")}
                      </Button>
                    </Space>
                  )}
                </Space>
              ),
            }))}
          />
        </Space>
      )}
    </Drawer>
  );
}

export default CeremonyReportsDrawer;
