import axios, { type AxiosInstance, type AxiosError } from 'axios'
import { getCookieValue } from '@shared/utils/cookie'

const MUTATING = new Set(['post', 'put', 'patch', 'delete'])

// Dev: set VITE_API_BASE_URL=http://localhost:8001/api in .env to bypass Vite proxy.
// Prod: leave unset — nginx serves /api from the same origin.
//
// Safety net: Vite bakes VITE_* into the bundle at BUILD time. If someone runs
// `vite build` on a machine whose .env has the dev localhost URL, every browser
// loading the bundle would try to hit ITS OWN localhost:8001 — a silent prod
// outage. Detect a localhost-flavored value in a production build and fall back.
function resolveApiBase(): string {
  const raw = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''
  if (import.meta.env.PROD && /localhost|127\.0\.0\.1|0\.0\.0\.0/i.test(raw)) {
    // ct2: ignore — intentional prod-misconfiguration guard, not debug logging
    // eslint-disable-next-line no-console
    console.warn(
      `[api/client] VITE_API_BASE_URL="${raw}" looks like a dev URL in a production build — falling back to "/api". ` +
        `Fix the build host's .env to omit VITE_API_BASE_URL (or set it to "/api").`,
    )
    return '/api'
  }
  return raw || '/api'
}

const API_BASE = resolveApiBase()

function createApiClient(surface: 'pub' | 'dash'): AxiosInstance {
  const instance = axios.create({
    baseURL: API_BASE,
    withCredentials: true,
    timeout: 10_000,
    headers: {
      Accept: 'application/json',
      'X-Requested-With': 'XMLHttpRequest',
    },
  })

  instance.interceptors.request.use((config) => {
    if (MUTATING.has(config.method?.toLowerCase() ?? '')) {
      const csrf = getCookieValue(`aeino_${surface}_csrf`)
      if (csrf) config.headers['X-CSRF-Token'] = csrf
    }
    return config
  })

  instance.interceptors.response.use(
    (res) => {
      // FX41: When the backend invalidates a user's permissions (e.g. role change, group removed),
      // it sets this header so the frontend can refetch the session without a full reload.
      if (res.headers?.['x-permissions-invalidated'] === '1') {
        window.dispatchEvent(new Event('aeino:permissions-invalidated'))
      }
      return res
    },
    (err: AxiosError) => {
      const code = (err.response?.data as { detail?: { code?: string } } | undefined)?.detail?.code
      // A previously-logged-in account that has just been suspended keeps a valid
      // session cookie, so every authenticated call returns 403 instead of 401.
      // Bounce it to /login (where the suspended message surfaces) rather than
      // leaving the user on a dashboard whose data silently fails to load.
      if (err.response?.status === 403 && code === 'auth.account_suspended') {
        window.location.href = '/login'
      } else if (err.response?.status === 401 && surface === 'dash') {
        window.location.href = '/login'
      }
      return Promise.reject(err)
    },
  )

  return instance
}

export const publicApi    = createApiClient('pub')
export const dashboardApi = createApiClient('pub')  // same session/CSRF as pub — aeino_pub_csrf is the only CSRF cookie set by the backend
