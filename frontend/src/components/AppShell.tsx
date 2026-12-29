"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  Bot,
  Boxes,
  Building2,
  Database,
  FileDown,
  LayoutDashboard,
  Lightbulb,
  LogOut,
  Menu,
  Plus,
  Settings,
  Sliders,
  Sparkles,
  Target,
  TrendingUp,
  Users,
  Wallet,
  X,
} from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { Badge, Button, Input, Modal, Select, cn } from "@/components/ui";

const NAV_GROUPS = [
  {
    label: "Workspace",
    items: [
      { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
      { href: "/datasets", label: "Data & Mapping", icon: Database },
      { href: "/analytics", label: "Deep Analytics", icon: BarChart3 },
      { href: "/insights", label: "AI Insights", icon: Lightbulb },
    ],
  },
  {
    label: "Intelligence & ML",
    items: [
      { href: "/forecasting", label: "Forecasting", icon: TrendingUp },
      { href: "/anomalies", label: "Anomalies", icon: Activity },
      { href: "/customers", label: "Customers", icon: Users },
      { href: "/inventory", label: "Inventory & Ops", icon: Boxes },
    ],
  },
  {
    label: "Strategy & AI",
    items: [
      { href: "/roadmap", label: "Action Plan & ROI", icon: Target },
      { href: "/finance", label: "Financials", icon: Wallet },
      { href: "/simulator", label: "What-If Simulator", icon: Sliders },
      { href: "/assistant", label: "AI Assistant", icon: Bot },
      { href: "/reports", label: "Reports", icon: FileDown },
    ],
  },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const {
    user,
    businesses,
    activeBusiness,
    modules,
    setActiveBusinessId,
    refreshBusinesses,
    logout,
    toast,
  } = useApp();

  const [mobileOpen, setMobileOpen] = useState(false);
  const [newBizOpen, setNewBizOpen] = useState(false);
  const [bizName, setBizName] = useState("");
  const [bizIndustry, setBizIndustry] = useState("auto");
  const [bizCurrency, setBizCurrency] = useState("INR");
  const [creating, setCreating] = useState(false);

  async function handleCreateBusiness(e: React.FormEvent) {
    e.preventDefault();
    if (!bizName.trim()) return;
    setCreating(true);
    try {
      const created = await apiFetch<{ id: string }>("/businesses", {
        method: "POST",
        body: JSON.stringify({
          name: bizName.trim(),
          industry: bizIndustry,
          currency: bizCurrency,
        }),
      });
      await refreshBusinesses();
      setActiveBusinessId(created.id);
      setNewBizOpen(false);
      setBizName("");
      toast("Business profile created. Upload your first dataset!", "success");
      router.push("/datasets");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to create business", "error");
    } finally {
      setCreating(false);
    }
  }

  const sidebarContent = (
    <div className="flex h-full flex-col bg-white border-r border-[#e5ece8]">
      {/* Brand */}
      <div className="flex h-16 items-center justify-between px-5 border-b border-[#eef3f0]">
        <Link href="/dashboard" className="flex items-center gap-2.5">
          <div className="flex size-8 items-center justify-center rounded-xl bg-[#0f3d2e] text-white shadow-sm">
            <Sparkles className="size-4" />
          </div>
          <div className="leading-none">
            <span className="text-[15px] font-semibold tracking-tight text-[#0f3d2e]">
              BizMind <span className="text-[#10b981]">AI</span>
            </span>
            <p className="text-[10px] font-medium text-[#6e7f78] mt-0.5">
              Universal BI Platform
            </p>
          </div>
        </Link>
        <button
          type="button"
          aria-label="Close navigation menu"
          className="lg:hidden rounded-lg p-1.5 text-[#5f6f68] hover:bg-[#f1f6f3] cursor-pointer"
          onClick={() => setMobileOpen(false)}
        >
          <X className="size-5" />
        </button>
      </div>

      {/* Business Switcher */}
      <div className="p-3 border-b border-[#eef3f0]">
        <div className="flex items-center justify-between px-1 mb-1.5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#73857d]">
            Active Business
          </span>
          <button
            onClick={() => setNewBizOpen(true)}
            className="inline-flex items-center gap-1 text-[11px] font-medium text-[#0f3d2e] hover:text-[#10b981] cursor-pointer"
          >
            <Plus className="size-3" /> New
          </button>
        </div>
        <Select
          aria-label="Select active business workspace"
          value={activeBusiness?.id || ""}
          onChange={(e) => {
            setActiveBusinessId(e.target.value);
            toast("Switched business workspace", "info");
          }}
          className="w-full h-9 text-xs font-medium bg-[#f7faf8]"
        >
          {businesses.length === 0 && <option value="">No businesses yet</option>}
          {businesses.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name} {b.is_synthetic_demo ? "(Demo)" : ""}
            </option>
          ))}
        </Select>
        {modules && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 px-1">
            <Badge variant="forest">{modules.industry_label}</Badge>
            {activeBusiness?.is_synthetic_demo && (
              <Badge variant="amber">Synthetic Demo</Badge>
            )}
          </div>
        )}
      </div>

      {/* Nav */}
      <nav className="flex-1 overflow-y-auto px-3 py-2.5 space-y-2.5">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <div className="px-2.5 mb-1 text-[10px] font-semibold uppercase tracking-wider text-[#7e8f88]">
              {group.label}
            </div>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const active = pathname === item.href || pathname.startsWith(item.href + "/");
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    onClick={() => setMobileOpen(false)}
                    className={cn(
                      "flex items-center gap-2.5 rounded-xl px-2.5 py-1.5 text-[13px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#10b981]",
                      active
                        ? "bg-[#0f3d2e] text-white shadow-sm"
                        : "text-[#42524b] hover:bg-[#f1f6f3] hover:text-[#0f3d2e]"
                    )}
                  >
                    <Icon className={cn("size-4", active ? "text-[#34d399]" : "text-[#6f8279]")} />
                    <span className="truncate">{item.label}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      {/* Footer Settings & Profile */}
      <div className="border-t border-[#eef3f0] p-3 space-y-1">
        <Link
          href="/settings"
          onClick={() => setMobileOpen(false)}
          className={cn(
            "flex items-center gap-2.5 rounded-xl px-2.5 py-2 text-[13px] font-medium transition-colors",
            pathname === "/settings"
              ? "bg-[#0f3d2e] text-white"
              : "text-[#42524b] hover:bg-[#f1f6f3]"
          )}
        >
          <Settings className="size-4" />
          <span>AI Settings</span>
        </Link>
        <div className="flex items-center justify-between rounded-xl bg-[#f7faf8] px-2.5 py-2 mt-1">
          <div className="min-w-0">
            <p className="truncate text-xs font-semibold text-[#18221e]">
              {user?.full_name || "Account"}
            </p>
            <p className="truncate text-[10px] text-[#6e7f78]">{user?.email}</p>
          </div>
          <button
            type="button"
            aria-label="Sign out"
            onClick={() => {
              logout();
              router.push("/");
            }}
            title="Sign out"
            className="rounded-lg p-1.5 text-[#5f6f68] hover:bg-white hover:text-red-600 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#10b981]"
          >
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[#f7faf8]">
      {/* Desktop sidebar */}
      <aside className="hidden lg:block lg:w-60 lg:shrink-0 lg:sticky lg:top-0 lg:h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/30" onClick={() => setMobileOpen(false)} />
          <aside className="relative z-10 w-64 max-w-[82vw] h-full">{sidebarContent}</aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-[#e5ece8] bg-white/90 px-4 lg:px-8 backdrop-blur">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              aria-label="Open navigation menu"
              className="lg:hidden rounded-lg p-1.5 text-[#0f3d2e] hover:bg-[#f0f5f2] cursor-pointer"
              onClick={() => setMobileOpen(true)}
            >
              <Menu className="size-5" />
            </button>
            <Building2 className="hidden sm:block size-4 text-[#0f3d2e]" />
            <span className="truncate text-sm font-semibold text-[#18221e]">
              {activeBusiness?.name || "Create or select a business"}
            </span>
            {activeBusiness?.is_synthetic_demo && (
              <Badge variant="amber" className="hidden sm:inline-flex">
                Synthetic Sample Data
              </Badge>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Link href="/datasets">
              <Button variant="secondary" size="sm">
                <Database className="size-3.5" />
                <span className="hidden sm:inline">Upload Data</span>
              </Button>
            </Link>
            <Link href="/assistant">
              <Button variant="primary" size="sm">
                <Bot className="size-3.5 text-[#34d399]" />
                <span className="hidden sm:inline">Ask BizMind</span>
              </Button>
            </Link>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-[1440px] w-full mx-auto">
          {children}
        </main>
      </div>

      {/* Create Business Modal */}
      <Modal
        open={newBizOpen}
        onClose={() => setNewBizOpen(false)}
        title="Create Business Profile"
        subtitle="Each business maintains completely isolated datasets, analytics, and scenarios."
        maxWidth="max-w-md"
      >
        <form onSubmit={handleCreateBusiness} className="space-y-4">
          <div>
            <label className="block text-xs font-medium text-[#42524b] mb-1">Business Name</label>
            <Input
              required
              placeholder="e.g., GreenLeaf Cafe"
              value={bizName}
              onChange={(e) => setBizName(e.target.value)}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-[#42524b] mb-1">Industry</label>
              <Select value={bizIndustry} onChange={(e) => setBizIndustry(e.target.value)} className="w-full">
                <option value="auto">Auto-detect from data</option>
                <option value="retail">Retail / Supermarket</option>
                <option value="restaurant">Restaurant / Food</option>
                <option value="textile">Textile / Apparel</option>
                <option value="manufacturing">Manufacturing</option>
                <option value="service">Service Business</option>
                <option value="other">Other</option>
              </Select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[#42524b] mb-1">Currency</label>
              <Select value={bizCurrency} onChange={(e) => setBizCurrency(e.target.value)} className="w-full">
                <option value="INR">INR (₹)</option>
                <option value="EUR">EUR (€)</option>
                <option value="GBP">GBP (£)</option>
                <option value="AED">AED</option>
                <option value="USD">USD ($)</option>
              </Select>
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setNewBizOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={creating}>
              Create Business
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
