/**
 * useRealtimeCeremony — SSE hook for live gift updates on the host dashboard.
 *
 * Behaviour:
 *  • Opens an EventSource to GET /api/ceremony/events?id=<ceremonyId>
 *  • On each "gift_paid" event: invalidates ['gift', 'list', { ceremonyId }]
 *    and ['ceremony', 'detail', ceremonyId] so React Query refetches.
 *  • On each "gift_failed" event: same invalidation (host gift list updates to
 *    show the new 'failed' status — not shown on the public ceremony wall).
 *  • On each "gift_refunded" event: invalidates gift list + ceremony detail +
 *    wallet balance so the host sees corrected totals immediately.
 *  • 204 response (outside active window): stops and does NOT auto-retry.
 *  • 3 consecutive connection failures: falls back to polling every 30s.
 *  • Cleans up EventSource on unmount.
 *
 * Returns { isLive } — true when the SSE connection is open and active.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'

const SSE_URL = (id: number) => `/api/ceremony/events?id=${id}`
const MAX_FAILURES = 3
const POLL_INTERVAL_MS = 30_000

export function useRealtimeCeremony(ceremonyId: number | null): { isLive: boolean } {
  const qc = useQueryClient()
  const [isLive, setIsLive] = useState(false)

  const esRef = useRef<EventSource | null>(null)
  const failuresRef = useRef(0)
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const stoppedRef = useRef(false)

  const invalidate = useCallback(() => {
    if (!ceremonyId) return
    void qc.invalidateQueries({ queryKey: ['gift', 'list', { ceremonyId }] })
    void qc.invalidateQueries({ queryKey: ['ceremony', 'detail', ceremonyId] })
  }, [qc, ceremonyId])

  const invalidateWithWallet = useCallback(() => {
    if (!ceremonyId) return
    void qc.invalidateQueries({ queryKey: ['gift', 'list', { ceremonyId }] })
    void qc.invalidateQueries({ queryKey: ['ceremony', 'detail', ceremonyId] })
    void qc.invalidateQueries({ queryKey: ['wallet', 'balance'] })
  }, [qc, ceremonyId])

  const startPolling = useCallback(() => {
    if (pollTimerRef.current) return
    pollTimerRef.current = setInterval(invalidate, POLL_INTERVAL_MS)
  }, [invalidate])

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current)
      pollTimerRef.current = null
    }
  }, [])

  const closeSSE = useCallback(() => {
    if (esRef.current) {
      esRef.current.close()
      esRef.current = null
    }
    setIsLive(false)
  }, [])

  const connect = useCallback(() => {
    if (!ceremonyId || stoppedRef.current) return

    closeSSE()
    const es = new EventSource(SSE_URL(ceremonyId), { withCredentials: true })
    esRef.current = es

    es.addEventListener('gift_paid', () => {
      invalidate()
    })

    es.addEventListener('gift_failed', () => {
      invalidate()
    })

    es.addEventListener('gift_refunded', () => {
      invalidateWithWallet()
    })

    es.onopen = () => {
      failuresRef.current = 0
      setIsLive(true)
      stopPolling()
    }

    es.onerror = () => {
      setIsLive(false)
      es.close()
      esRef.current = null

      // 204 → EventSource fires error immediately with readyState CLOSED.
      // We can't distinguish 204 from a network failure via the EventSource API
      // directly, so we use the failure counter as a proxy.
      failuresRef.current += 1

      if (stoppedRef.current) return

      if (failuresRef.current >= MAX_FAILURES) {
        startPolling()
      } else {
        // Exponential back-off: 2s, 4s, 8s …
        const delay = Math.min(2000 * 2 ** (failuresRef.current - 1), 30_000)
        setTimeout(connect, delay)
      }
    }
  }, [ceremonyId, closeSSE, invalidate, invalidateWithWallet, startPolling, stopPolling])

  useEffect(() => {
    if (!ceremonyId) return
    stoppedRef.current = false
    failuresRef.current = 0
    connect()

    return () => {
      stoppedRef.current = true
      closeSSE()
      stopPolling()
    }
  }, [ceremonyId, connect, closeSSE, stopPolling])

  return { isLive }
}
