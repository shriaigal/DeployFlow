import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { authApi } from "../services/endpoints";
import { refreshAccessToken, tokenStore } from "../services/api";
import type { User } from "../types";

interface AuthState {
  user: User | null; loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (b: { full_name: string; email: string; password: string; confirm_password: string }) => Promise<void>;
  logout: () => Promise<void>;
  setUser: (u: User) => void;
}
const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => { // restore session from the refresh token, if any
    let alive = true;
    (async () => {
      try {
        if (tokenStore.refresh()) { await refreshAccessToken(); const me = await authApi.me(); if (alive) setUser(me); }
      } catch { tokenStore.clear(); }
      finally { if (alive) setLoading(false); }
    })();
    const onForcedLogout = () => setUser(null);
    window.addEventListener("df:logout", onForcedLogout);
    return () => { alive = false; window.removeEventListener("df:logout", onForcedLogout); };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const t = await authApi.login({ email, password });
    tokenStore.set(t.access_token, t.refresh_token);
    setUser(await authApi.me());
  }, []);
  const register = useCallback(async (b: Parameters<AuthState["register"]>[0]) => {
    await authApi.register(b);
    await login(b.email, b.password);
  }, [login]);
  const logout = useCallback(async () => {
    const rt = tokenStore.refresh();
    try { if (rt) await authApi.logout(rt); } catch { /* token revoked or backend down: still sign out locally */ }
    tokenStore.clear(); setUser(null);
  }, []);

  const value = useMemo(() => ({ user, loading, login, register, logout, setUser }), [user, loading, login, register, logout]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
export function useAuth() { const c = useContext(Ctx); if (!c) throw new Error("useAuth outside AuthProvider"); return c; }
