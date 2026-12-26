import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Loader2, Users } from 'lucide-react'
import { toast } from 'sonner'

import { dashboardApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import type { OrderCreateOut, OrderPreviewOut } from '@shared/types/invitation'
import { formatNumber } from '@shared/utils/format'
import DispatchProgress from '@dashboard/components/invite/DispatchProgress'
import { useInvitationOrdersQuery } from '@dashboard/hooks/useInvitation'
import MessageReview from '@dashboard/components/invite/MessageReview'
import OrderHistory from '@dashboard/components/invite/OrderHistory'
import OrderSummary from '@dashboard/components/invite/OrderSummary'

/**
 * Approve the text, pay.
 *
 * Split from `InvitePage` rather than bolted onto it because the two do
 * genuinely different jobs: that page edits a list and can be revisited a
 * hundred times, this one is a purchase the host makes once per batch and whose
 * message is snapshotted the moment they pay.
 *
 * The host chooses nothing about the price: it is a flat, admin-set fee per
 * pending guest, computed by the server (an admin formula can override it) and
 * carried in the preview. The client renders that total and never derives it.
 */
export default function InviteSendPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { id: idParam } = useParams<{ id: string }>()
  const ceremonyId = Number(idParam)
  const enabled = Number.isFinite(ceremonyId) && ceremonyId > 0

  const [accepted, setAccepted] = useState(false)

  const previewQuery = useQuery<OrderPreviewOut>({
    queryKey: ['invitation', 'order', 'preview', ceremonyId],
    queryFn: () =>
      dashboardApi
        .get<OrderPreviewOut>('/invitations/order/preview', {
          params: { ceremony_id: ceremonyId },
        })
        .then((r) => r.data),
    enabled,
    // Money screen — never serve a stale price.
    staleTime: 0,
    refetchOnMount: 'always',
  })

  const ordersQuery = useInvitationOrdersQuery(ceremonyId, enabled)

  const preview = previewQuery.data
  const orders = ordersQuery.data

  const createMutation = useMutation({
    mutationFn: () =>
      dashboardApi
        .post<OrderCreateOut>(
          '/invitations/order',
          { accept_message: accepted },
          { params: { ceremony_id: ceremonyId } },
        )
        .then((r) => r.data),
    onSuccess: (result) => {
      if (result.payment_url) {
        // Full navigation, not a router push — the gateway is another origin.
        window.location.assign(result.payment_url)
        return
      }
      // Nothing to charge: the order is already paid and queued.
      toast.success(t('invite.send.queued'))
      void queryClient.invalidateQueries({ queryKey: ['invitation'] })
    },
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  if (previewQuery.isLoading) {
    return (
      <div className="min-h-dvh pb-24 flex items-center justify-center bg-paper">
        <Loader2 size={32} className="text-primary animate-spin" />
      </div>
    )
  }

  if (previewQuery.isError || !preview) {
    return (
      <div className="min-h-dvh pb-24 flex flex-col bg-paper" dir="rtl">
        <main className="flex-1 flex items-center justify-center px-6">
          <div className="text-center">
            <p className="text-sm text-gray-500 mb-4">{mapBackendError(previewQuery.error, t)}</p>
            <button
              onClick={() => navigate(`/ceremonies/${ceremonyId}/invite`)}
              className="inline-flex items-center gap-1.5 text-sm text-primary font-bold"
            >
              <ArrowRight size={15} />
              {t('invite.send.back_to_list')}
            </button>
          </div>
        </main>
      </div>
    )
  }

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 flex items-center gap-3">
        <button
          onClick={() => navigate(`/ceremonies/${ceremonyId}/invite`)}
          className="w-9 h-9 flex items-center justify-center rounded-xl hover:bg-gray-100 transition-colors"
          aria-label={t('buttons.back')}
        >
          <ArrowRight size={18} className="text-gray-600" />
        </button>
        <div className="flex-1 min-w-0">
          <h1 className="text-sm font-bold text-gray-900">{t('invite.send.title')}</h1>
          <p className="text-xs text-gray-400 truncate">{preview.ceremony_title}</p>
        </div>
      </header>

      <main className="max-w-lg mx-auto px-4 py-5 space-y-4">
        <section className="flex items-center gap-2.5 rounded-2xl bg-white border border-gray-100 p-4">
          <Users size={17} className="text-primary shrink-0" />
          <p className="text-xs text-gray-600 leading-relaxed">
            {preview.pending_count > 0
              ? t('invite.send.pending_count', {
                  pendingCount: formatNumber(preview.pending_count),
                })
              : t('invite.send.nothing_pending')}
          </p>
        </section>

        {orders && <DispatchProgress data={orders} />}

        {preview.pending_count > 0 && (
          <>
            <MessageReview
              body={preview.message_preview}
              sampleGuestName={preview.sample_guest_name}
              bodyLength={preview.body_length}
              maxBodyLength={preview.max_body_length}
              accepted={accepted}
              onAccept={setAccepted}
            />

            <OrderSummary
              recipientCount={preview.pending_count}
              perRecipientFeeRial={preview.per_recipient_fee_rial}
              totalFeeRial={preview.total_fee_rial}
              accepted={accepted}
              submitting={createMutation.isPending}
              onSubmit={() => createMutation.mutate()}
            />
          </>
        )}

        {orders && orders.orders.length > 0 && <OrderHistory orders={orders.orders} />}
      </main>
    </div>
  )
}
