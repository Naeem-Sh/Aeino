import { formatNumber } from "@shared/utils/format";
import { useState, useCallback, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  message,
  Modal,
  Popconfirm,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import {
  BankOutlined,
  CheckCircleOutlined,
  HistoryOutlined,
  IdcardOutlined,
  StopOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { api, endpoints, mapBackendError } from "@api";
import type {
  HostUserCeremonyItem,
  HostUserDetail,
  HostUserListItem,
  UserBankCardItem,
  UserBankCardListOut,
  VerificationOverrideOut,
} from "@shared/types/models";
import { DangerousActionConfirm } from "@shared/components/DangerousActionConfirm";
import { useTableFilter } from "@shared/hooks/useTableFilter";
import { withColumnFilters, type ExportableColumn } from "@shared/hooks/withColumnFilters";
import { persianPagination } from "@shared/utils/pagination";
import { NESTED_TABLE_BODY_HEIGHT } from "@shared/utils/tableLayout";
import { FitTableCard } from "@shared/components/FitTableCard";

const { Title, Text } = Typography;
const { Search } = Input;

export default function HostUsersPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [searchQ, setSearchQ] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 20;
  const [detailId, setDetailId] = useState<number | null>(null);
  const [suspendTarget, setSuspendTarget] = useState<{ id: number; phone: string } | null>(null);
  const [suspendReason, setSuspendReason] = useState("");
  const [bankTarget, setBankTarget] = useState<{ id: number; phone: string } | null>(null);
  const [bankReason, setBankReason] = useState("");

  const listQ = useQuery({
    queryKey: ["host-users", "search", searchQ, page, pageSize],
    queryFn: () =>
      api.get<{ items: HostUserListItem[]; total: number; page: number; page_size: number }>(
        endpoints.hostUsers.search,
        { q: searchQ || undefined, page, page_size: pageSize }
      ),
  });

  const detailQ = useQuery({
    queryKey: ["host-users", "detail", detailId],
    queryFn: () => api.get<HostUserDetail>(endpoints.hostUsers.detail, { id: detailId }),
    enabled: detailId !== null,
  });

  const suspendMut = useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) =>
      api.post<{ ok: boolean }>(endpoints.hostUsers.suspend, { reason }, { id }),
    onSuccess: () => {
      setSuspendTarget(null);
      setSuspendReason("");
      qc.invalidateQueries({ queryKey: ["host-users"] });
      message.success(t("hostUsers.suspendSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const unsuspendMut = useMutation({
    mutationFn: (id: number) =>
      api.post<{ ok: boolean }>(endpoints.hostUsers.unsuspend, {}, { id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["host-users"] });
      message.success(t("hostUsers.unsuspendSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const bankCardsQ = useQuery({
    queryKey: ["host-users", "bank-cards", bankTarget?.id],
    queryFn: () =>
      api.get<UserBankCardListOut>(endpoints.verifications.userBankCards, {
        user_id: bankTarget?.id,
      }),
    enabled: bankTarget !== null,
    staleTime: 0,
  });

  const approveCardMut = useMutation({
    mutationFn: ({ cardId, reason }: { cardId: number; reason: string }) =>
      api.put<VerificationOverrideOut>(
        endpoints.verifications.approveShebaOwner,
        { reason },
        { id: cardId }
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["host-users", "bank-cards"] });
      qc.invalidateQueries({ queryKey: ["host-users"] });
      message.success(t("hostUsers.bankApproveSuccess"));
    },
    onError: (err) => message.error(mapBackendError(err, t)),
  });

  const goToJourney = useCallback((userId: number) => {
    navigate(`/support/user-journey?user_id=${userId}`);
  }, [navigate]);

  const handleSearch = useCallback((v: string) => {
    setSearchQ(v);
    setPage(1);
  }, []);

  const closeDetail = useCallback(() => setDetailId(null), []);
  const closeSuspend = useCallback(() => { setSuspendTarget(null); setSuspendReason(""); }, []);
  const closeBank = useCallback(() => setBankTarget(null), []);

  const rows = useMemo(() => listQ.data?.items ?? [], [listQ.data]);
  const tableFilter = useTableFilter(rows);

  const hostUsersColumns = useMemo((): ExportableColumn<HostUserListItem>[] => [
    {
      title: t("hostUsers.phone"),
      dataIndex: "phone",
      width: 155,
      render: (v: string) => (
        <Text code style={{ direction: "ltr", unicodeBidi: "embed" }}>
          {v}
        </Text>
      ),
    },
    {
      title: t("hostUsers.fullName"),
      dataIndex: "full_name",
      width: 200,
      ellipsis: true,
      render: (v: string | null) => v ?? "—",
    },
    {
      title: t("hostUsers.kycStatus"),
      dataIndex: "bank_verified",
      width: 130,
      render: (_: unknown, r: HostUserListItem) => (
        <Tag color={r.bank_verified ? "green" : "orange"}>
          {r.bank_verified ? t("hostUsers.bankApproved") : t("hostUsers.bankPending")}
        </Tag>
      ),
    },
    {
      title: t("hostUsers.isActive"),
      width: 110,
      render: (_: unknown, r: HostUserListItem) => (
        <Tag color={r.suspended_at ? "warning" : r.is_active ? "success" : "default"}>
          {r.suspended_at
            ? t("hostUsers.suspended")
            : r.is_active
            ? t("hostUsers.active")
            : t("common.no")}
        </Tag>
      ),
    },
    {
      title: t("hostUsers.ceremonyCount"),
      dataIndex: "ceremony_count",
      width: 110,
      align: "center" as const,
      render: (v: number) => formatNumber(v),
      renderText: (v) => formatNumber(v as number),
    },
    {
      title: t("common.actions"),
      width: 420,
      render: (_: unknown, r: HostUserListItem) => (
        <Space size="small" wrap>
          <Button
            size="small"
            icon={<IdcardOutlined />}
            onClick={() => setDetailId(r.id)}
            
          >
            {t("common.details")}
          </Button>
          <Button
            size="small"
            icon={<HistoryOutlined />}
            onClick={() => goToJourney(r.id)}
          >
            {t("hostUsers.trackJourney")}
          </Button>
          <Button
            size="small"
            icon={<BankOutlined />}
            onClick={() => {
              setBankTarget({ id: r.id, phone: r.phone });
              setBankReason(t("hostUsers.bankReasonDefault"));
            }}
            
          >
            {t("hostUsers.verifyBank")}
          </Button>
          {r.suspended_at ? (
            <Popconfirm
              title={t("hostUsers.unsuspendConfirm")}
              onConfirm={() => unsuspendMut.mutate(r.id)}
              okButtonProps={{ loading: unsuspendMut.isPending }}
            >
              <Button size="small" icon={<CheckCircleOutlined />}>
                {t("hostUsers.unsuspend")}
              </Button>
            </Popconfirm>
          ) : (
            <Button
              danger
              size="small"
              icon={<StopOutlined />}
              onClick={() => {
                setSuspendTarget({ id: r.id, phone: r.phone });
                setSuspendReason("");
              }}
            >
              {t("hostUsers.suspend")}
            </Button>
          )}
        </Space>
      ),
    },
  ], [t, goToJourney, unsuspendMut]);

  // The two drawer tables are host data in their own right — a host's ceremonies
  // and their bank cards — so they get the same filtering as any other list.
  // Their sources are read defensively because the hooks run before the drawer
  // ever opens.
  const ceremonyRows = useMemo(
    () => detailQ.data?.recent_ceremonies ?? [],
    [detailQ.data],
  );
  const ceremonyFilter = useTableFilter(ceremonyRows);

  const ceremonyColumns = useMemo(
    (): ExportableColumn<HostUserCeremonyItem>[] => [
      { title: "ID", dataIndex: "id", width: 60 },
      { title: t("hostUsers.colTitle"), dataIndex: "display_name" },
      {
        title: t("hostUsers.colStatus"),
        dataIndex: "status",
        width: 110,
        render: (v: string) => <Tag>{v}</Tag>,
        renderText: (v) => String(v ?? ""),
      },
    ],
    [t],
  );

  const { columns: ceremonyCols, ExportBar: CeremonyExportBar } = useMemo(
    () =>
      withColumnFilters(ceremonyColumns, ceremonyFilter, {
        export: { title: t("hostUsers.recentCeremonies") },
      }),
    [ceremonyColumns, ceremonyFilter, t],
  );

  const bankCardRows = useMemo(() => bankCardsQ.data?.items ?? [], [bankCardsQ.data]);
  const bankCardFilter = useTableFilter(bankCardRows);

  const bankCardColumns = useMemo(
    (): ExportableColumn<UserBankCardItem>[] => [
      {
        title: t("hostUsers.bankCardCol"),
        render: (_: unknown, c: UserBankCardItem) => (
          <Text code style={{ direction: "ltr", unicodeBidi: "embed" }}>
            ****{c.card_last_4}
          </Text>
        ),
        width: 100,
      },
      {
        title: t("hostUsers.bankShebaCol"),
        dataIndex: "sheba_masked",
        render: (v: string) => (
          <Text style={{ direction: "ltr", unicodeBidi: "embed", fontSize: 12 }}>{v}</Text>
        ),
      },
      {
        title: t("hostUsers.bankHolderCol"),
        dataIndex: "holder_name",
        ellipsis: true,
      },
      {
        title: t("hostUsers.bankStatusCol"),
        width: 120,
        render: (_: unknown, c: UserBankCardItem) =>
          c.sheba_owner_verified_at ? (
            <Tag color="green">{t("hostUsers.bankApproved")}</Tag>
          ) : (
            <Tag color="orange">{t("hostUsers.bankPending")}</Tag>
          ),
      },
      {
        title: t("common.actions"),
        width: 110,
        render: (_: unknown, c: UserBankCardItem) =>
          c.sheba_owner_verified_at ? (
            <CheckCircleOutlined style={{ color: "#52c41a" }} />
          ) : (
            <Popconfirm
              title={t("hostUsers.bankApproveConfirm")}
              disabled={bankReason.trim().length < 4}
              onConfirm={() =>
                approveCardMut.mutate({
                  cardId: c.bank_card_id,
                  reason: bankReason.trim(),
                })
              }
            >
              <Button
                type="primary"
                size="small"
                icon={<CheckCircleOutlined />}
                disabled={bankReason.trim().length < 4}
                loading={approveCardMut.isPending}
              >
                {t("hostUsers.bankApprove")}
              </Button>
            </Popconfirm>
          ),
      },
    ],
    [t, bankReason, approveCardMut],
  );

  const { columns: bankCardCols, ExportBar: BankCardExportBar } = useMemo(
    () =>
      withColumnFilters(bankCardColumns, bankCardFilter, {
        export: { title: t("hostUsers.verifyBankTitle") },
      }),
    [bankCardColumns, bankCardFilter, t],
  );


  const { columns, ExportBar } = useMemo(
    () =>
      withColumnFilters(hostUsersColumns, tableFilter, {
        export: { title: t("nav.hostUsers") },
      }),
    [hostUsersColumns, tableFilter, t],
  );

  return (
    <div className="fit-page">
      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <Title level={3} style={{ margin: 0 }}>
            {t("hostUsers.title")}
          </Title>
          <Search
            placeholder={t("hostUsers.searchPlaceholder")}
            onSearch={handleSearch}
            allowClear
            style={{ width: 300 }}
          />
        </div>
      </Card>

      <FitTableCard toolbar={<ExportBar />}>
        {(scrollY) => (
          <Table<HostUserListItem>
            rowKey="id"
            size="small"
            dataSource={tableFilter.filteredData}
            loading={listQ.isLoading}
            pagination={persianPagination({
              current: page,
              pageSize,
              total: listQ.data?.total ?? 0,
              onChange: setPage,
              position: ["topLeft"],
            })}
            columns={columns}
            scroll={{ x: 1125, y: scrollY }}
          />
        )}
      </FitTableCard>

      {/* Detail Drawer */}
      <Drawer
        title={t("hostUsers.detail")}
        open={detailId !== null}
        onClose={closeDetail}
        width={600}
      >
        {detailQ.isLoading && (
          <div style={{ textAlign: "center", padding: 40 }}>
            <Spin size="large" />
          </div>
        )}
        {detailQ.data && (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Descriptions column={2} bordered size="small">
              <Descriptions.Item label={t("hostUsers.phone")} span={2}>
                <Text code style={{ direction: "ltr", unicodeBidi: "embed" }}>
                  {detailQ.data.phone}
                </Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("hostUsers.fullName")}>
                {detailQ.data.full_name ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label={t("hostUsers.kycStatus")}>
                <Tag color={detailQ.data.bank_verified ? "green" : "orange"}>
                  {detailQ.data.bank_verified
                    ? t("hostUsers.bankApproved")
                    : t("hostUsers.bankPending")}
                </Tag>
              </Descriptions.Item>
              {detailQ.data.national_id && (
                <Descriptions.Item label={t("hostUsers.nationalId")}>
                  {detailQ.data.national_id}
                </Descriptions.Item>
              )}
              {detailQ.data.birth_date && (
                <Descriptions.Item label={t("hostUsers.birthDate")}>
                  {detailQ.data.birth_date}
                </Descriptions.Item>
              )}
              {detailQ.data.iban && (
                <Descriptions.Item label={t("hostUsers.iban")} span={2}>
                  <Text code style={{ fontSize: 12 }}>
                    {detailQ.data.iban}
                  </Text>
                </Descriptions.Item>
              )}
              {detailQ.data.bank_account_name && (
                <Descriptions.Item label={t("hostUsers.bankAccountName")} span={2}>
                  {detailQ.data.bank_account_name}
                </Descriptions.Item>
              )}
              <Descriptions.Item label={t("hostUsers.totalGifts")}>
                {formatNumber(detailQ.data.gift_count_as_payer)}
              </Descriptions.Item>
              <Descriptions.Item label={t("hostUsers.totalPaid")}>
                {formatNumber(detailQ.data.gift_total_paid_rial)}
              </Descriptions.Item>
            </Descriptions>

            {detailQ.data.suspended_at && (
              <Alert
                type="warning"
                showIcon
                message={t("hostUsers.suspended")}
                description={detailQ.data.suspended_reason ?? "—"}
              />
            )}

            {detailQ.data.recent_ceremonies.length > 0 && (
              <Card size="small" title={t("hostUsers.recentCeremonies")}>
                <CeremonyExportBar style={{ marginBottom: 8 }} />
                <Table<HostUserCeremonyItem>
                  size="small"
                  rowKey="id"
                  dataSource={ceremonyFilter.filteredData}
                  pagination={false}
                  columns={ceremonyCols}
                  scroll={{ x: 600, y: NESTED_TABLE_BODY_HEIGHT }}
                />
              </Card>
            )}
          </Space>
        )}
      </Drawer>

      {/* Suspend Modal */}
      <Modal
        title={t("hostUsers.suspend")}
        open={suspendTarget !== null}
        onCancel={closeSuspend}
        footer={null}
        destroyOnClose
      >
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Alert
            type="warning"
            showIcon
            message={t("hostUsers.suspend")}
            description={t("hostUsers.suspendPhoneDesc", { phone: suspendTarget?.phone ?? "" })}
          />
          <Form layout="vertical">
            <Form.Item
              label={t("hostUsers.suspendReason")}
              validateStatus={
                suspendReason.trim().length > 0 && suspendReason.trim().length < 5
                  ? "error"
                  : ""
              }
              help={
                suspendReason.trim().length > 0 && suspendReason.trim().length < 5
                  ? t("hostUsers.suspendReasonMinLen")
                  : ""
              }
            >
              <Input.TextArea
                rows={3}
                value={suspendReason}
                onChange={(e) => setSuspendReason(e.target.value)}
                maxLength={500}
                showCount
              />
            </Form.Item>
          </Form>
          {suspendReason.trim().length >= 5 && suspendTarget && (
            <DangerousActionConfirm
              expectedValue={suspendTarget.phone}
              label={t("hostUsers.suspendConfirmLabel")}
              buttonText={t("hostUsers.suspend")}
              loading={suspendMut.isPending}
              danger
              onConfirm={() => {
                if (suspendTarget) {
                  suspendMut.mutate({ id: suspendTarget.id, reason: suspendReason.trim() });
                }
              }}
            />
          )}
        </Space>
      </Modal>

      {/* Bank-identity verification Modal */}
      <Modal
        title={t("hostUsers.verifyBankTitle")}
        open={bankTarget !== null}
        onCancel={closeBank}
        footer={null}
        width={640}
        destroyOnClose
      >
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Alert
            type="info"
            showIcon
            message={t("hostUsers.verifyBankIntro")}
            description={t("hostUsers.verifyBankDesc", { phone: bankTarget?.phone ?? "" })}
          />

          <Form layout="vertical" style={{ marginBottom: 0 }}>
            <Form.Item
              label={t("hostUsers.bankReasonLabel")}
              style={{ marginBottom: 0 }}
              validateStatus={bankReason.trim().length > 0 && bankReason.trim().length < 4 ? "error" : ""}
              help={
                bankReason.trim().length > 0 && bankReason.trim().length < 4
                  ? t("hostUsers.bankReasonMinLen")
                  : ""
              }
            >
              <Input.TextArea
                rows={2}
                value={bankReason}
                onChange={(e) => setBankReason(e.target.value)}
                maxLength={500}
                showCount
              />
            </Form.Item>
          </Form>

          {bankCardsQ.isLoading && (
            <div style={{ textAlign: "center", padding: 24 }}>
              <Spin />
            </div>
          )}

          {bankCardsQ.data && bankCardsQ.data.items.length === 0 && (
            <Empty description={t("hostUsers.bankNoCards")} />
          )}

          {bankCardsQ.data && bankCardsQ.data.items.length > 0 && (
            <>
              <BankCardExportBar style={{ marginBottom: 8 }} />
              <Table<UserBankCardItem>
                size="small"
                rowKey="bank_card_id"
                dataSource={bankCardFilter.filteredData}
                pagination={false}
                columns={bankCardCols}
                scroll={{ x: 900, y: NESTED_TABLE_BODY_HEIGHT }}
              />
            </>
          )}
        </Space>
      </Modal>
    </div>
  );
}
