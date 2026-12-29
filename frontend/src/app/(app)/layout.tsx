"use client";

import React, { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { AppShell } from "@/components/AppShell";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { user, loadingAuth } = useApp();
  const router = useRouter();

  useEffect(() => {
    if (!loadingAuth && !user) {
      router.replace("/");
    }
  }, [loadingAuth, user, router]);

  if (loadingAuth || !user) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#f7faf8]">
        <div className="flex items-center gap-2.5 text-sm font-medium text-[#0f3d2e]">
          <Loader2 className="size-4 animate-spin text-[#10b981]" />
          Loading BizMind AI workspace...
        </div>
      </div>
    );
  }

  return <AppShell>{children}</AppShell>;
}
