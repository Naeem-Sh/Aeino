import { ReactNode, createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, endpoints } from "@api";
import { queryClient } from "@shared/queryClient";
import type { AdminMe } from "@shared/types/models";

interface AuthState {
  user: AdminMe | null;
  loading: boolean;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
  setUser: (u: AdminMe | null) => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AdminMe | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const me = await api.get<AdminMe>(endpoints.auth.me);
      setUser(me);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.post(endpoints.auth.logout);
    } catch {
      // ignore — we're tearing down anyway
    }
    setUser(null);
    // Clears every cached query so the next admin to log in on this tab
    // never sees a stale cross-account value (mirrors the aeino_frontend fix).
    queryClient.clear();
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const value = useMemo<AuthState>(() => ({ user, loading, refresh, logout, setUser }), [user, loading, refresh, logout]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

// Permission helpers — match the backend's entity × activity model.

export type ActivityKey = "can_view" | "can_create" | "can_edit" | "can_delete" | "can_print" | "can_export";

export function useHasPermission(entityKey: string, activity: ActivityKey = "can_view"): boolean {
  const { user } = useAuth();
  if (!user) return false;
  if (user.is_super_admin) return true;
  const row = user.permissions?.[entityKey];
  return !!row?.[activity];
}
