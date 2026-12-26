import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'

import { publicApi } from '@api/client'
import { useAuthContext } from '@providers/AuthProvider'

import GiftHistoryConsentModal from './GiftHistoryConsentModal'

interface ConsentStatus {
  state: 'not_asked' | 'show_all' | 'blur_pre_reg' | 'revealed'
  decided_at: string | null
  revealed_at: string | null
  pre_registration_count: number
}

/**
 * Mounts the gift-history consent welcome modal once per authenticated user.
 *
 * Triggers when:
 *  - User is logged in.
 *  - Current route is a dashboard route (not the public ceremony/gift flow).
 *  - GET /api/profile/gift-history/status returns state=not_asked AND
 *    pre_registration_count > 0.
 *
 * The query is fetched lazily, so the public surface never hits the endpoint.
 */
export default function ConsentModalGate(): React.ReactElement | null {
  const { user } = useAuthContext()
  const location = useLocation()
  const queryClient = useQueryClient()
  const [dismissedInSession, setDismissedInSession] = useState(false)

  // Only trigger on dashboard routes — public/landing/ceremony pages don't.
  const isDashboardRoute =
    location.pathname.startsWith('/dashboard') ||
    location.pathname.startsWith('/profile') ||
    location.pathname.startsWith('/ceremonies') ||
    location.pathname.startsWith('/gifts/my')

  const enabled = !!user && isDashboardRoute && !dismissedInSession

  const { data } = useQuery<ConsentStatus>({
    queryKey: ['profile', 'gift-history', 'status'],
    queryFn: () =>
      publicApi
        .get<ConsentStatus>('/profile/gift-history/status')
        .then((r) => r.data),
    enabled,
    staleTime: 60_000,
  })

  // Reset session-dismiss flag if the user logs out and back in.
  useEffect(() => {
    if (!user) setDismissedInSession(false)
  }, [user])

  if (!enabled || !data) return null

  const shouldShow =
    data.state === 'not_asked' && data.pre_registration_count > 0

  if (!shouldShow) return null

  return (
    <GiftHistoryConsentModal
      open
      preRegistrationCount={data.pre_registration_count}
      onDecided={() => {
        setDismissedInSession(true)
        void queryClient.invalidateQueries({
          queryKey: ['profile', 'gift-history', 'status'],
        })
      }}
    />
  )
}
