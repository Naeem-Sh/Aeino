import { createContext, useContext, useEffect, useState } from 'react'
import { publicApi } from '@api'

interface CurrentUser {
  id: number
  phone: string
  full_name: string | null
  role: string
  kyc_status: string
  /** ISO datetime once profile-driven identity verification has completed.
   * Null = identity NOT verified → dashboard nav is gated to Profile-only. */
  host_identity_verified_at: string | null
}

interface AuthContextValue {
  user: CurrentUser | null
  loading: boolean
  setUser: (u: CurrentUser | null) => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null)
  const [loading, setLoading] = useState(true)

  const fetchUser = () =>
    publicApi
      .get<CurrentUser>('/auth/me')
      .then((res) => setUser(res.data))
      .catch(() => setUser(null))

  useEffect(() => {
    fetchUser().finally(() => setLoading(false))
  }, [])

  // FX42: Re-fetch /auth/me when the backend signals permissions were invalidated
  // (e.g. an admin changed this user's role or removed them from a group).
  useEffect(() => {
    window.addEventListener('aeino:permissions-invalidated', fetchUser)
    return () => window.removeEventListener('aeino:permissions-invalidated', fetchUser)
  }, [])

  return (
    <AuthContext.Provider value={{ user, loading, setUser }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuthContext(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuthContext must be used inside AuthProvider')
  return ctx
}
