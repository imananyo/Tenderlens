"use client";

import { useRouter } from "next/navigation";
import * as React from "react";

import { api, tokens } from "@/lib/api";
import type { User } from "@/lib/types";

type AuthState = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (data: { email: string; password: string; full_name: string; company_name: string }) => Promise<void>;
  logout: () => void;
  reload: () => Promise<void>;
};

const Ctx = React.createContext<AuthState>({
  user: null, loading: true, login: async () => {}, signup: async () => {}, logout: () => {}, reload: async () => {},
});

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = React.useState<User | null>(null);
  const [loading, setLoading] = React.useState(true);

  const reload = React.useCallback(async () => {
    if (!tokens.access) { setUser(null); setLoading(false); return; }
    try { setUser(await api<User>("/api/auth/me")); } catch { tokens.clear(); setUser(null); } finally { setLoading(false); }
  }, []);

  React.useEffect(() => { reload(); }, [reload]);

  const login = async (email: string, password: string) => {
    const r = await api<{ access_token: string; refresh_token: string; user: User }>("/api/auth/login", { body: { email, password } });
    tokens.set(r.access_token, r.refresh_token);
    await reload();
  };
  const signup = async (data: { email: string; password: string; full_name: string; company_name: string }) => {
    const r = await api<{ access_token: string; refresh_token: string }>("/api/auth/signup", { body: data });
    tokens.set(r.access_token, r.refresh_token);
    await reload();
  };
  const logout = () => { tokens.clear(); setUser(null); };

  return <Ctx.Provider value={{ user, loading, login, signup, logout, reload }}>{children}</Ctx.Provider>;
}

export const useAuth = () => React.useContext(Ctx);

/** Redirects to /login when the visitor is signed out. Returns the user once known. */
export function useRequireAuth(): User | null {
  const { user, loading } = useAuth();
  const router = useRouter();
  React.useEffect(() => {
    if (!loading && !user) router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
  }, [loading, user, router]);
  return user;
}
