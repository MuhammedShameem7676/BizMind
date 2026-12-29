"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { apiFetch, getStoredBusinessId, getStoredToken, setStoredBusinessId, setStoredToken } from "@/lib/api";
import type { Business, BusinessModulesResponse, User } from "@/lib/types";

interface ToastItem {
  id: number;
  message: string;
  type: "success" | "error" | "info";
}

interface AppContextValue {
  user: User | null;
  loadingAuth: boolean;
  businesses: Business[];
  activeBusiness: Business | null;
  modules: BusinessModulesResponse | null;
  setActiveBusinessId: (id: string) => void;
  refreshBusinesses: () => Promise<Business[]>;
  refreshModules: (bizId?: string) => Promise<void>;
  loginWithToken: (token: string, user: User) => Promise<void>;
  logout: () => void;
  toast: (message: string, type?: "success" | "error" | "info") => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loadingAuth, setLoadingAuth] = useState(true);
  const [businesses, setBusinesses] = useState<Business[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [modules, setModules] = useState<BusinessModulesResponse | null>(null);
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const toast = useCallback((message: string, type: "success" | "error" | "info" = "info") => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, message, type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3800);
  }, []);

  const refreshModules = useCallback(async (bizId?: string) => {
    const target = bizId || activeId;
    if (!target) {
      setModules(null);
      return;
    }
    try {
      const m = await apiFetch<BusinessModulesResponse>(`/businesses/${target}/modules`);
      setModules(m);
    } catch {
      setModules(null);
    }
  }, [activeId]);

  const refreshBusinesses = useCallback(async (): Promise<Business[]> => {
    try {
      const list = await apiFetch<Business[]>("/businesses");
      setBusinesses(list);
      const saved = getStoredBusinessId();
      const chosen = list.find((b) => b.id === saved) || list[0] || null;
      if (chosen) {
        setActiveId(chosen.id);
        setStoredBusinessId(chosen.id);
      } else {
        setActiveId(null);
        setStoredBusinessId(null);
      }
      return list;
    } catch {
      return [];
    }
  }, []);

  const setActiveBusinessId = useCallback((id: string) => {
    setActiveId(id);
    setStoredBusinessId(id);
  }, []);

  useEffect(() => {
    if (activeId && user) {
      refreshModules(activeId);
    }
  }, [activeId, user, refreshModules]);

  const loginWithToken = useCallback(async (token: string, nextUser: User) => {
    setStoredToken(token);
    setUser(nextUser);
    await refreshBusinesses();
  }, [refreshBusinesses]);

  const logout = useCallback(() => {
    setStoredToken(null);
    setStoredBusinessId(null);
    setUser(null);
    setBusinesses([]);
    setActiveId(null);
    setModules(null);
  }, []);

  useEffect(() => {
    async function boot() {
      const tok = getStoredToken();
      if (!tok) {
        setLoadingAuth(false);
        return;
      }
      try {
        const me = await apiFetch<User>("/auth/me");
        setUser(me);
        await refreshBusinesses();
      } catch {
        setStoredToken(null);
        setUser(null);
      } finally {
        setLoadingAuth(false);
      }
    }
    boot();
  }, [refreshBusinesses]);

  const activeBusiness = businesses.find((b) => b.id === activeId) || null;

  return (
    <AppContext.Provider
      value={{
        user,
        loadingAuth,
        businesses,
        activeBusiness,
        modules,
        setActiveBusinessId,
        refreshBusinesses,
        refreshModules,
        loginWithToken,
        logout,
        toast,
      }}
    >
      {children}
      {/* Toast Stack */}
      <div className="fixed bottom-5 right-5 z-[100] flex flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`rounded-xl border px-4 py-2.5 text-sm font-medium shadow-lg transition-all ${
              t.type === "success"
                ? "border-[#a7f3d0] bg-[#ecfdf5] text-[#065f46]"
                : t.type === "error"
                ? "border-red-200 bg-red-50 text-red-800"
                : "border-[#dce6e0] bg-white text-[#18221e]"
            }`}
          >
            {t.message}
          </div>
        ))}
      </div>
    </AppContext.Provider>
  );
}

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp must be used inside AppProvider");
  return ctx;
}
