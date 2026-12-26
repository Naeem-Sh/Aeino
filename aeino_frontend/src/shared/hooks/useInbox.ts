import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { dashboardApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import { useAuthContext } from '@providers/AuthProvider'
import { INBOX_UNREAD_POLL_MS } from '@shared/constants'
import type { InboxListOut, InboxMarkReadOut, InboxUnreadOut } from '@shared/types/notification'

/**
 * The badge on the account avatar.
 *
 * Its own endpoint, not `useInboxQuery().data.unread`: this runs on every
 * screen with a header, and a `COUNT(*)` is a fraction of the cost of the page
 * of message bodies behind the list.
 *
 * Polling is unconditional while a session exists, because the thing it is
 * watching for arrives from a scheduler job the browser has no other signal
 * about — a guest is sent their invitation minutes after the host pays, with no
 * navigation of their own to hang a refetch on.
 */
export function useUnreadCountQuery() {
  const { user } = useAuthContext()
  return useQuery<InboxUnreadOut>({
    queryKey: ['inbox', 'unread'],
    queryFn: () =>
      dashboardApi.get<InboxUnreadOut>('/notifications/inbox/unread-count').then((r) => r.data),
    enabled: !!user,
    staleTime: INBOX_UNREAD_POLL_MS,
    refetchInterval: INBOX_UNREAD_POLL_MS,
    // The one query worth refetching on focus: a user coming back to the tab
    // after reading an SMS is exactly who wants to find the message waiting.
    refetchOnWindowFocus: true,
  })
}

export function useInboxQuery(page: number) {
  const { user } = useAuthContext()
  return useQuery<InboxListOut>({
    queryKey: ['inbox', 'list', page],
    queryFn: () =>
      dashboardApi
        .get<InboxListOut>('/notifications/inbox', { params: { page } })
        .then((r) => r.data),
    enabled: !!user,
    staleTime: 0,
    refetchOnMount: 'always',
  })
}

/**
 * Opening a message, and clearing the whole inbox.
 *
 * Both invalidate the list *and* the badge: the badge is a separate query, so
 * without that second invalidation a user would read every message and still
 * carry the dot until the poll came round.
 *
 * No optimistic update — this is also what puts the read mark on a host's guest
 * list, and showing the guest a state the server has not accepted would let the
 * two surfaces disagree about something the host reads as fact.
 */
export function useInboxActions() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()

  function invalidate() {
    void queryClient.invalidateQueries({ queryKey: ['inbox'] })
  }

  const markRead = useMutation({
    mutationFn: (id: number) =>
      dashboardApi
        .post<InboxMarkReadOut>('/notifications/inbox/read', undefined, { params: { id } })
        .then((r) => r.data),
    onSuccess: invalidate,
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  const markAllRead = useMutation({
    mutationFn: () =>
      dashboardApi.post<InboxMarkReadOut>('/notifications/inbox/read-all').then((r) => r.data),
    onSuccess: invalidate,
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  return { markRead, markAllRead }
}
