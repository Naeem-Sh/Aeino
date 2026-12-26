import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { dashboardApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import type {
  OrderListOut,
  RecipientDeleteOut,
  RecipientListOut,
} from '@shared/types/invitation'
import { INVITE_DISPATCH_POLL_MS } from '@shared/constants'

/**
 * The guest list of one ceremony.
 *
 * Two pages read it — the invite page shows the first few rows, the
 * "all guests" page shows every one — and they share this key on purpose, so
 * opening the full list is a cache hit and an edit made on either page shows up
 * on the other without a refetch.
 */
export function useRecipientListQuery(ceremonyId: number) {
  return useQuery<RecipientListOut>({
    queryKey: ['invitation', 'recipients', ceremonyId],
    queryFn: () =>
      dashboardApi
        .get<RecipientListOut>('/invitations/recipients', { params: { ceremony_id: ceremonyId } })
        .then((r) => r.data),
    enabled: Number.isFinite(ceremonyId) && ceremonyId > 0,
    // Each row now carries its own dispatch tick, so the list goes stale on its
    // own while a send runs. `queued` is precisely the set of rows whose tick is
    // about to change, which makes this self-limiting: the polling stops when
    // the last one lands, with no dependency on the orders query.
    //
    // The in-app read mark (ADR 0038) is deliberately *not* polled for. It
    // changes when a guest opens their invitation, which can be days later or
    // never, so any condition covering it would either poll forever or guess a
    // window. The list refetches on mount, which is when a host actually looks.
    refetchInterval: (query) =>
      (query.state.data?.recipients ?? []).some((r) => r.status === 'queued')
        ? INVITE_DISPATCH_POLL_MS
        : false,
  })
}

/**
 * Send orders and the per-recipient dispatch tally for one ceremony.
 *
 * A send moves without the user touching anything, so this is the one
 * invitation query that polls — and only while something is actually in flight,
 * which is why the interval is a function of the data rather than a constant
 * `refetchInterval`. Both the send page and the ceremony page's report card
 * read it, so a host watching either sees the same live numbers.
 */
export function useInvitationOrdersQuery(ceremonyId: number, enabled = true) {
  return useQuery<OrderListOut>({
    queryKey: ['invitation', 'orders', ceremonyId],
    queryFn: () =>
      dashboardApi
        .get<OrderListOut>('/invitations/orders', { params: { ceremony_id: ceremonyId } })
        .then((r) => r.data),
    enabled: enabled && Number.isFinite(ceremonyId) && ceremonyId > 0,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchInterval: (query) =>
      (query.state.data?.orders ?? []).some(
        (o) => o.status === 'paid' || o.status === 'sending',
      )
        ? INVITE_DISPATCH_POLL_MS
        : false,
  })
}

/**
 * Row-level edit and delete, shared by both pages that render the list.
 *
 * `busyId` is a single id rather than a set because the table only ever puts
 * one row in flight: the edit form replaces the row it belongs to, and delete
 * disables its own row's buttons while it runs.
 */
export function useRecipientRowActions(ceremonyId: number) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [busyId, setBusyId] = useState<number | null>(null)

  function invalidate() {
    void queryClient.invalidateQueries({ queryKey: ['invitation', 'recipients', ceremonyId] })
  }

  const updateMutation = useMutation({
    mutationFn: (payload: { id: number; full_name: string; phone: string }) =>
      dashboardApi.patch(
        '/invitations/recipients',
        { full_name: payload.full_name, phone: payload.phone },
        { params: { id: payload.id } },
      ),
    onSuccess: invalidate,
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) =>
      dashboardApi.delete<RecipientDeleteOut>('/invitations/recipients', { params: { id } }),
    onSuccess: invalidate,
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  async function handleEdit(id: number, values: { full_name: string; phone: string }) {
    setBusyId(id)
    try {
      await updateMutation.mutateAsync({ id, ...values })
      return true
    } catch {
      return false
    } finally {
      setBusyId(null)
    }
  }

  function handleDelete(id: number) {
    setBusyId(id)
    deleteMutation.mutate(id, { onSettled: () => setBusyId(null) })
  }

  return { busyId, handleEdit, handleDelete }
}
