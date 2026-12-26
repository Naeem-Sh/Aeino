import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BookUser,
  FileSpreadsheet,
  Loader2,
  Send,
  Trash2,
  UserPlus,
  Users,
} from 'lucide-react'
import { toast } from 'sonner'

import { dashboardApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import type {
  DraftRecipient,
  RecipientBulkOut,
  RecipientDeleteOut,
  RecipientSource,
  RejectedRecipient,
} from '@shared/types/invitation'
import { RECIPIENT_PREVIEW_COUNT } from '@shared/constants'
import { normalizePhone } from '@shared/utils/phone'
import { formatNumber } from '@shared/utils/format'
import EmptyState from '@shared/ui/EmptyState'
import ContactPickerPanel from '@dashboard/components/invite/ContactPickerPanel'
import DraftReviewPanel from '@dashboard/components/invite/DraftReviewPanel'
import { judgeDrafts } from '@dashboard/components/invite/judgeDrafts'
import FileImportPanel from '@dashboard/components/invite/FileImportPanel'
import ManualEntryPanel, { type ManualForm } from '@dashboard/components/invite/ManualEntryPanel'
import DispatchProgress from '@dashboard/components/invite/DispatchProgress'
import RecipientTable from '@dashboard/components/invite/RecipientTable'
import { isRecipientEditable } from '@dashboard/components/invite/dispatchStatus'
import {
  useInvitationOrdersQuery,
  useRecipientListQuery,
  useRecipientRowActions,
} from '@dashboard/hooks/useInvitation'

type Method = RecipientSource

const METHODS: { key: Method; icon: typeof UserPlus; labelKey: string }[] = [
  { key: 'manual', icon: UserPlus, labelKey: 'invite.method.manual' },
  { key: 'excel', icon: FileSpreadsheet, labelKey: 'invite.method.excel' },
  { key: 'contacts', icon: BookUser, labelKey: 'invite.method.contacts' },
]

/**
 * The host's guest list for one ceremony.
 *
 * Three ways in — typing, a spreadsheet, the device address book — but one way
 * out: every method produces the same draft rows and posts to the same bulk
 * endpoint, so validation, de-duplication and the per-ceremony cap are decided
 * in exactly one place instead of three.
 *
 * Composing and paying for a send happens on `InviteSendPage`, but what became
 * of one belongs here rather than on a page of its own: the answer to "did my
 * guests get it" is per-guest, and the list of guests is this page. The summary
 * at the top and the tick beside each name are two readings of the same data.
 */
export default function InvitePage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { id: idParam } = useParams<{ id: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const ceremonyId = Number(idParam)

  const [method, setMethod] = useState<Method>('manual')
  const [drafts, setDrafts] = useState<DraftRecipient[]>([])
  const [draftSource, setDraftSource] = useState<RecipientSource>('excel')
  const [truncated, setTruncated] = useState(0)
  const [rejected, setRejected] = useState<RejectedRecipient[]>([])
  const [confirmClear, setConfirmClear] = useState(false)
  const inviteParam = searchParams.get('invite')
  const inviteCode = searchParams.get('code')
  const returnToastShown = useRef(false)

  const listQuery = useRecipientListQuery(ceremonyId)
  const ordersQuery = useInvitationOrdersQuery(ceremonyId)
  const { busyId, handleEdit, handleDelete } = useRecipientRowActions(ceremonyId)

  const data = listQuery.data
  const recipients = useMemo(() => data?.recipients ?? [], [data])
  const preview = useMemo(
    () => recipients.slice(0, RECIPIENT_PREVIEW_COUNT),
    [recipients],
  )
  // Everyone a send has not acted on yet — the only rows «حذف همه» can take,
  // and the only ones a new order will pick up. Offering the button against the
  // full total promised to delete guests the server now refuses to touch.
  const removable = useMemo(
    () => recipients.filter((r) => isRecipientEditable(r.status)),
    [recipients],
  )
  const existingPhones = useMemo(
    () => new Set(recipients.map((r) => normalizePhone(r.phone))),
    [recipients],
  )
  const judged = useMemo(
    () => judgeDrafts(drafts, existingPhones),
    [drafts, existingPhones],
  )
  const readyDrafts = useMemo(
    () => judged.filter((j) => j.problem === null).map((j) => j.draft),
    [judged],
  )

  const remaining = data?.remaining ?? 0
  const atCapacity = data !== undefined && remaining <= 0

  const invalidate = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ['invitation', 'recipients', ceremonyId] })
  }, [queryClient, ceremonyId])

  // The gateway returns the host here, because this is the page that answers
  // what they just paid for — the summary above and a tick per guest. The order
  // was marked paid server-side during the redirect, so everything invitation
  // is stale the moment this mounts.
  useEffect(() => {
    if (!inviteParam || returnToastShown.current) return
    returnToastShown.current = true
    if (inviteParam === 'paid') {
      toast.success(t('invite.send.paid'))
      void queryClient.invalidateQueries({ queryKey: ['invitation'] })
    } else {
      const reason = inviteCode ? ` (${inviteCode})` : ''
      toast.error(`${t('invite.send.payment_failed')}${reason}`)
    }
    const next = new URLSearchParams(searchParams)
    next.delete('invite')
    next.delete('code')
    setSearchParams(next, { replace: true })
  }, [inviteParam, inviteCode, searchParams, setSearchParams, queryClient, t])

  // ─── mutations ────────────────────────────────────────────────────────────

  const addMutation = useMutation({
    mutationFn: (payload: { source: RecipientSource; rows: DraftRecipient[] }) =>
      dashboardApi
        .post<RecipientBulkOut>(
          '/invitations/recipients',
          {
            source: payload.source,
            recipients: payload.rows.map((d) => ({
              full_name: d.full_name,
              phone: d.phone,
              ...(d.row === undefined ? {} : { row: d.row }),
            })),
          },
          { params: { ceremony_id: ceremonyId } },
        )
        .then((r) => r.data),
    onSuccess: (result) => {
      setRejected(result.rejected)
      invalidate()
    },
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  const clearMutation = useMutation({
    mutationFn: () =>
      dashboardApi.delete<RecipientDeleteOut>('/invitations/recipients/all', {
        params: { ceremony_id: ceremonyId },
      }),
    onSuccess: (res) => {
      setConfirmClear(false)
      toast.success(t('invite.cleared', { deletedCount: formatNumber(res.data.deleted) }))
      invalidate()
    },
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  // ─── handlers ─────────────────────────────────────────────────────────────

  async function handleManualAdd(values: ManualForm): Promise<boolean> {
    const result = await addMutation.mutateAsync({
      source: 'manual',
      rows: [{ key: 'manual', full_name: values.full_name, phone: values.phone }],
    })
    if (result.added_count === 1) {
      toast.success(t('invite.added_one'))
      return true
    }
    const reason = result.rejected[0]?.reason
    toast.error(reason ? t(`invite.problem.${reason}`) : t('errors.unknown'))
    return false
  }

  function stageDrafts(source: RecipientSource, next: DraftRecipient[], dropped = 0) {
    setDraftSource(source)
    setDrafts(next)
    setTruncated(dropped)
    setRejected([])
  }

  function patchDraft(key: string, patch: Partial<DraftRecipient>) {
    setDrafts((prev) => prev.map((d) => (d.key === key ? { ...d, ...patch } : d)))
  }

  function removeDraft(key: string) {
    setDrafts((prev) => prev.filter((d) => d.key !== key))
  }

  async function submitDrafts() {
    if (readyDrafts.length === 0) return
    const result = await addMutation.mutateAsync({ source: draftSource, rows: readyDrafts })
    // Keep only the rows the server did not take, so a second attempt after a
    // fix does not re-send the ones already stored.
    const storedPhones = new Set(result.added.map((r) => r.phone))
    setDrafts((prev) => prev.filter((d) => !storedPhones.has(normalizePhone(d.phone))))
    setTruncated(0)
    if (result.added_count > 0) {
      toast.success(t('invite.added_many', { addedCount: formatNumber(result.added_count) }))
    }
  }

  // ─── render ───────────────────────────────────────────────────────────────

  if (listQuery.isLoading) {
    return (
      <div className="min-h-dvh pb-24 flex items-center justify-center bg-paper">
        <Loader2 size={32} className="text-primary animate-spin" />
      </div>
    )
  }

  if (listQuery.isError || !data) {
    return (
      <div className="min-h-dvh pb-24 flex flex-col bg-paper" dir="rtl">
        <main className="flex-1 flex items-center justify-center px-6">
          <div className="text-center">
            <p className="text-sm text-gray-500 mb-4">{t('errors.ceremony.not_found')}</p>
            <button
              onClick={() => navigate('/ceremonies')}
              className="inline-flex items-center gap-1.5 text-sm text-primary font-bold"
            >
              <ArrowRight size={15} />
              {t('ceremony.back_to_list')}
            </button>
          </div>
        </main>
      </div>
    )
  }

  const usedRatio = data.max_recipients > 0 ? data.total / data.max_recipients : 0

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 flex items-center gap-3">
        <button
          onClick={() => navigate(`/ceremonies/${ceremonyId}`)}
          className="w-9 h-9 flex items-center justify-center rounded-xl hover:bg-gray-100 transition-colors"
          aria-label={t('buttons.back')}
        >
          <ArrowRight size={18} className="text-gray-600" />
        </button>
        <div className="flex-1 min-w-0">
          <h1 className="text-sm font-bold text-gray-900">{t('invite.title')}</h1>
          <p className="text-xs text-gray-400 truncate">{data.ceremony_title}</p>
        </div>
      </header>

      <main className="max-w-lg mx-auto px-4 py-5 space-y-4">
        {/* First, because a host arriving from the payment gateway is asking
            one question and it is this one. Renders nothing until a send has
            actually reached someone. */}
        {ordersQuery.data && <DispatchProgress data={ordersQuery.data} />}

        <p className="text-xs text-gray-500 leading-relaxed">{t('invite.intro')}</p>

        {/* Capacity — both numbers come from the server so the admin panel can
            move the cap without a frontend deploy. */}
        <section className="bg-white rounded-2xl border border-gray-100 p-4">
          <div className="flex items-baseline justify-between gap-2">
            <p className="text-sm font-bold text-gray-900">
              {t('invite.counter', {
                totalCount: formatNumber(data.total),
                maxCount: formatNumber(data.max_recipients),
              })}
            </p>
            {removable.length > 0 && (
              <button
                type="button"
                onClick={() => setConfirmClear(true)}
                className="flex items-center gap-1 text-xs text-gray-400 hover:text-rose-600"
              >
                <Trash2 size={13} />
                {t('invite.clear_all')}
              </button>
            )}
          </div>
          <div className="mt-2.5 h-1.5 bg-gray-100 rounded-full overflow-hidden">
            <div
              className="h-full bg-primary rounded-full transition-[width]"
              style={{ width: `${Math.min(100, Math.round(usedRatio * 100))}%` }}
            />
          </div>
          {atCapacity && (
            <p className="mt-2 text-xs text-amber-700">{t('invite.at_capacity')}</p>
          )}
        </section>

        {/* Entry methods */}
        <section className="bg-white rounded-2xl border border-gray-100 overflow-hidden">
          <div className="grid grid-cols-3 border-b border-gray-100">
            {METHODS.map(({ key, icon: Icon, labelKey }) => (
              <button
                key={key}
                type="button"
                onClick={() => setMethod(key)}
                aria-pressed={method === key}
                className={`flex flex-col items-center gap-1 py-3 text-[11px] font-bold transition-colors ${
                  method === key
                    ? 'text-primary bg-amber-50 border-b-2 border-primary'
                    : 'text-gray-400 border-b-2 border-transparent'
                }`}
              >
                <Icon size={17} />
                {t(labelKey)}
              </button>
            ))}
          </div>
          <div className="p-4">
            {method === 'manual' && (
              <ManualEntryPanel
                disabled={atCapacity}
                submitting={addMutation.isPending}
                onAdd={handleManualAdd}
              />
            )}
            {method === 'excel' && (
              <FileImportPanel
                disabled={atCapacity}
                importMaxRows={data.import_max_rows}
                onParsed={(next, dropped) => stageDrafts('excel', next, dropped)}
                onError={(msg) => toast.error(msg)}
              />
            )}
            {method === 'contacts' && (
              <ContactPickerPanel
                disabled={atCapacity}
                onPicked={(next) => stageDrafts('contacts', next)}
                onError={(msg) => toast.error(msg)}
              />
            )}
          </div>
        </section>

        <DraftReviewPanel
          drafts={drafts}
          judged={judged}
          submitting={addMutation.isPending}
          truncated={truncated}
          onChange={patchDraft}
          onRemove={removeDraft}
          onSubmit={() => void submitDrafts()}
          onCancel={() => stageDrafts(draftSource, [])}
        />

        {rejected.length > 0 && (
          <section className="bg-rose-50 border border-rose-200 rounded-2xl p-4">
            <p className="flex items-center gap-1.5 text-xs font-bold text-rose-700 mb-2">
              <AlertTriangle size={14} />
              {t('invite.rejected_title', { rejectedCount: formatNumber(rejected.length) })}
            </p>
            <ul className="space-y-1.5">
              {rejected.slice(0, 20).map((item, i) => (
                <li
                  key={`${item.phone}-${i}`}
                  className="text-xs text-rose-800 flex items-center justify-between gap-2"
                >
                  <span className="truncate">
                    {item.full_name || t('invite.rejected_no_name')}
                    {item.row !== null && (
                      <span className="text-rose-400">
                        {' '}
                        ({t('invite.review.row_label', { rowNumber: item.row })})
                      </span>
                    )}
                  </span>
                  <span className="shrink-0 text-rose-600">{t(`invite.problem.${item.reason}`)}</span>
                </li>
              ))}
              {rejected.length > 20 && (
                <li className="text-xs text-rose-500">
                  {t('invite.review.more_rows', {
                    moreCount: formatNumber(rejected.length - 20),
                  })}
                </li>
              )}
            </ul>
          </section>
        )}

        {/* The way out of this page. Deliberately below the list rather than in
            the header: a host should have seen who is on it before they buy a
            send for them. */}
        {data.total > 0 && (
          <button
            type="button"
            onClick={() => navigate(`/ceremonies/${ceremonyId}/invite/send`)}
            className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-xl py-3 active:scale-[0.98] transition-transform"
          >
            <Send size={15} />
            {t('invite.send.cta')}
          </button>
        )}

        {/* A preview, not the list. Beyond a few rows the table pushes the three
            entry methods and the send button off a phone screen, and the host
            loses the page's actual controls to a list they only need to skim
            here. The whole list — and the search that only makes sense against a
            whole list — lives one tap away. */}
        <section className="space-y-3">
          <h2 className="text-sm font-bold text-gray-900">{t('invite.list.title')}</h2>

          {recipients.length === 0 ? (
            <div className="bg-white rounded-2xl border border-gray-100">
              <EmptyState
                Icon={Users}
                title={t('invite.list.empty_title')}
                description={t('invite.list.empty_desc')}
              />
            </div>
          ) : (
            <>
              <RecipientTable
                recipients={preview}
                busyId={busyId}
                onEdit={handleEdit}
                onDelete={handleDelete}
              />
              {data.total > preview.length ? (
                <button
                  type="button"
                  onClick={() => navigate(`/ceremonies/${ceremonyId}/invite/recipients`)}
                  className="w-full flex items-center justify-center gap-1.5 bg-white border border-gray-200 text-gray-700 font-bold text-sm rounded-xl py-3 hover:border-gray-300 active:scale-[0.98] transition-transform"
                >
                  {t('invite.list.view_all', { totalCount: formatNumber(data.total) })}
                  <ArrowLeft size={15} />
                </button>
              ) : (
                <p className="text-xs text-gray-400 text-center">
                  {t('invite.list.count_summary', {
                    recipientCount: formatNumber(data.total),
                  })}
                </p>
              )}
            </>
          )}
        </section>
      </main>

      {confirmClear && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 px-4"
          onClick={() => setConfirmClear(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="invite-clear-title"
            className="w-full max-w-sm bg-white rounded-3xl p-6 space-y-4"
            onClick={(e) => e.stopPropagation()}
            dir="rtl"
          >
            <div className="flex items-start gap-3">
              <span className="w-10 h-10 rounded-2xl bg-amber-50 flex items-center justify-center flex-shrink-0">
                <AlertTriangle size={19} className="text-amber-500" />
              </span>
              <div className="min-w-0">
                <h2 id="invite-clear-title" className="text-base font-bold text-gray-900">
                  {t('invite.clear_confirm_title')}
                </h2>
                <p className="mt-1 text-xs text-gray-500 leading-relaxed">
                  {t('invite.clear_confirm_body', {
                    totalCount: formatNumber(removable.length),
                  })}
                </p>
              </div>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setConfirmClear(false)}
                disabled={clearMutation.isPending}
                className="flex-1 bg-primary text-primary-fg text-sm font-bold rounded-xl py-3 disabled:opacity-60 active:scale-[0.98] transition-transform"
              >
                {t('buttons.cancel')}
              </button>
              <button
                type="button"
                onClick={() => clearMutation.mutate()}
                disabled={clearMutation.isPending}
                className="flex-1 flex items-center justify-center gap-2 border border-red-200 text-red-600 text-sm font-bold rounded-xl py-3 hover:bg-red-50 disabled:opacity-60 transition-colors"
              >
                {clearMutation.isPending && <Loader2 size={15} className="animate-spin" />}
                {t('invite.clear_all')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
