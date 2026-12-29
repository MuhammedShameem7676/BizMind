"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { motion } from "framer-motion";
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Bot,
  Calendar,
  Download,
  Filter,
  Lightbulb,
  RotateCcw,
  Send,
  Sliders,
  Sparkles,
  Target,
  Upload,
  Wrench,
  X,
} from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { downloadCsv, formatCurrency, formatNumber } from "@/lib/format";
import { MarketBasketSection } from "@/components/dashboard/MarketBasketSection";
import {
  ActivityHeatmapView,
  ParetoChartView,
  PriceVolumeBubbleView,
  SparklineMini,
  TreemapChartView,
  WaterfallChartView,
} from "@/components/dashboard/DynamicVisuals";
import {
  Badge,
  Button,
  EmptyState,
  Input,
  Modal,
  Select,
  Skeleton,
} from "@/components/ui";

interface FilterDim {
  column: string;
  concept: string;
  label: string;
  unique_count: number;
  options: Array<{ value: string; count: number }>;
}

interface OverviewMetric {
  key: string;
  label: string;
  value: number | null;
  previous_value: number | null;
  delta_pct: number | null;
  sublabel?: string | null;
  is_currency: boolean;
  available: boolean;
  reason?: string | null;
  explanation: string;
  sparkline: Array<{ v: number }>;
}

interface SalesSheetOption {
  sheet_id: string;
  filename: string;
  sheet_name: string;
  label: string;
  row_count: number;
  has_cost: boolean;
  has_category: boolean;
}

interface CommandCentreData {
  has_data: boolean;
  source?: string | null;
  active_sheet_id?: string | null;
  sales_sheet_options?: SalesSheetOption[];
  total_rows_matched?: number;
  active_filter_count?: number;
  date_range?: { start: string; end: string } | null;
  last_updated?: string;
  warnings?: string[];
  overview_metrics: OverviewMetric[];
  available_charts: Array<{ id: string; label: string; group: string }>;
  trends?: Array<{ period: string; revenue: number; cumulative_revenue: number; gross_profit?: number | null; quantity?: number | null; orders: number }>;
  waterfall?: Array<{ step: string; base: number; value: number; display: number; type: string }>;
  category_treemap?: Array<{ name: string; value: number; share_pct: number }>;
  expense_treemap?: Array<{ name: string; value: number; share_pct: number }>;
  pareto_products?: Array<{ product: string; revenue: number; cumulative_pct: number; gross_profit?: number | null; quantity?: number | null; orders: number }>;
  price_volume_scatter?: Array<{ product: string; avg_price: number; quantity: number; revenue: number; profit?: number | null }>;
  weekday_heatmap?: Array<{ week: string; day: string; day_idx: number; revenue: number }>;
  weekday_summary?: Array<{ day: string; avg_revenue: number }>;
  variant_matrix?: Array<{ variant: string; revenue: number }>;
  customer_snapshot?: { summary: Record<string, number>; segments: Array<{ segment: string; customers: number; revenue: number; revenue_share_pct: number }> } | null;
  inventory_snapshot?: { summary: Record<string, number>; items: Array<{ item: string; current_stock: number; reorder_point: number; status: string; days_of_stock_remaining: number | null }> } | null;
  production_trend?: Array<{ period: string; output: number; scrap: number }> | null;
}

interface InsightPreview {
  id: string;
  priority: "high" | "medium" | "low";
  category: string;
  title: string;
  explanation: string;
  business_impact: string;
  recommended_action: string;
  evidence: Array<{ label: string; value: string }>;
}

export default function DashboardPage() {
  const { user, activeBusiness, modules, toast } = useApp();

  const [cc, setCc] = useState<CommandCentreData | null>(null);
  const [filterDefs, setFilterDefs] = useState<FilterDim[]>([]);
  const [selectedFilters, setSelectedFilters] = useState<Record<string, string[]>>({});
  const [openDimMenu, setOpenDimMenu] = useState<string | null>(null);
  const [dimSearch, setDimSearch] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [granularity, setGranularity] = useState<"daily" | "weekly" | "monthly">("daily");
  const [trendMode, setTrendMode] = useState<"period" | "cumulative">("period");
  const [activeChartId, setActiveChartId] = useState<string>("category_treemap");
  const [selectedSheetId, setSelectedSheetId] = useState<string>("");
  const [loading, setLoading] = useState(false);

  // Health score & insights preview
  const [health, setHealth] = useState<{ health_score?: number; score_grade?: string; total_estimated_upside?: number } | null>(null);
  const [insightsData, setInsightsData] = useState<{ ai_status?: string; provider?: string; executive_summary?: string | null; insights: InsightPreview[] } | null>(null);

  // Metric drill-down modal
  const [metricModal, setMetricModal] = useState<OverviewMetric | null>(null);

  // Record drill-down modal
  const [drillOpen, setDrillOpen] = useState(false);
  const [drillTitle, setDrillTitle] = useState("");
  const [drillData, setDrillData] = useState<{ columns: string[]; rows: Record<string, unknown>[]; total_matched: number; source: string | null } | null>(null);

  // Inline Business Question Explorer (reuses real AI Assistant)
  const [quickQ, setQuickQ] = useState("");
  const [asking, setAsking] = useState(false);
  const [quickAns, setQuickAns] = useState<{
    content: string;
    ai_status?: string;
    provider?: string | null;
    tools?: string[];
    evidence?: Array<{ label: string; value: string }>;
  } | null>(null);

  // Compact What-If Simulator
  const [sim, setSim] = useState({ price: 0, cost: 0, volume: 0, expense: 0 });
  const [simOut, setSimOut] = useState<{ baseline: { net_profit: number; revenue: number }; projected: { net_profit: number; revenue: number; profit_margin_pct: number }; deltas: { profit_delta: number } } | null>(null);

  const loadCommandCentre = useCallback(async () => {
    if (!activeBusiness) return;
    setLoading(true);
    try {
      const res = await apiFetch<CommandCentreData>(
        `/businesses/${activeBusiness.id}/analytics/command-centre`,
        {
          method: "POST",
          body: JSON.stringify({
            start_date: startDate || null,
            end_date: endDate || null,
            granularity,
            filters: selectedFilters,
            sheet_id: selectedSheetId || null,
          }),
        }
      );
      setCc(res);
      // Auto-select first supported explorer chart if current isn't available
      const explorerChoices = (res.available_charts || []).filter(
        (c) => !["revenue_trend", "revenue_waterfall"].includes(c.id)
      );
      setActiveChartId((prev) =>
        explorerChoices.length > 0 && !explorerChoices.some((c) => c.id === prev)
          ? explorerChoices[0].id
          : prev
      );
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load dashboard", "error");
    } finally {
      setLoading(false);
    }
  }, [activeBusiness, startDate, endDate, granularity, selectedFilters, selectedSheetId, toast]);

  useEffect(() => {
    if (!activeBusiness) return;
    setSelectedSheetId("");
    setSelectedFilters({});
    setStartDate("");
    setEndDate("");
    setQuickAns(null);
    setSim({ price: 0, cost: 0, volume: 0, expense: 0 });
    apiFetch<{ has_data: boolean; health_score?: number; score_grade?: string; total_estimated_upside?: number }>(
      `/businesses/${activeBusiness.id}/impact`
    )
      .then((r) => setHealth(r.has_data ? r : null))
      .catch(() => setHealth(null));
    // Load fast deterministic findings for instant dashboard paint (never blocks on live Gemini call!)
    apiFetch<{ ai_status?: string; provider?: string; executive_summary?: string | null; insights: InsightPreview[] }>(
      `/businesses/${activeBusiness.id}/insights?use_ai=false`
    )
      .then((r) => setInsightsData(r))
      .catch(() => setInsightsData(null));
  }, [activeBusiness?.id]);

  useEffect(() => {
    if (!activeBusiness) return;
    const qs = selectedSheetId ? `?sheet_id=${encodeURIComponent(selectedSheetId)}` : "";
    apiFetch<{ dimensions: FilterDim[] }>(`/businesses/${activeBusiness.id}/analytics/filters${qs}`)
      .then((r) => setFilterDefs(r.dimensions || []))
      .catch(() => setFilterDefs([]));
  }, [activeBusiness?.id, selectedSheetId]);

  useEffect(() => {
    loadCommandCentre();
  }, [loadCommandCentre]);

  // Debounced compact What-If simulation
  useEffect(() => {
    if (!activeBusiness || !cc?.has_data) return;
    const t = setTimeout(() => {
      apiFetch<{ available: boolean; baseline: { net_profit: number; revenue: number }; projected: { net_profit: number; revenue: number; profit_margin_pct: number }; deltas: { profit_delta: number } }>(
        `/businesses/${activeBusiness.id}/finance/simulate`,
        {
          method: "POST",
          body: JSON.stringify({
            price_change_pct: sim.price,
            cost_change_pct: sim.cost,
            volume_change_pct: sim.volume,
            expense_change_pct: sim.expense,
            save: false,
          }),
        }
      )
        .then((r) => setSimOut(r.available ? r : null))
        .catch(() => setSimOut(null));
    }, 220);
    return () => clearTimeout(t);
  }, [activeBusiness?.id, cc?.has_data, sim]);

  function toggleFilterValue(col: string, val: string) {
    setSelectedFilters((prev) => {
      const cur = prev[col] || [];
      const next = cur.includes(val) ? cur.filter((x) => x !== val) : [...cur, val];
      const out = { ...prev };
      if (next.length) out[col] = next;
      else delete out[col];
      return out;
    });
  }

  function clearAllFilters() {
    setSelectedFilters({});
    setStartDate("");
    setEndDate("");
  }

  async function openRecordsDrillDown(filterType: string, filterValue: string, title: string) {
    if (!activeBusiness) return;
    setDrillTitle(title);
    setDrillOpen(true);
    try {
      const qs = new URLSearchParams({ filter_type: filterType, filter_value: filterValue, limit: "60" });
      const res = await apiFetch<{ columns: string[]; rows: Record<string, unknown>[]; total_matched: number; source: string | null }>(
        `/businesses/${activeBusiness.id}/analytics/drilldown?${qs}`
      );
      setDrillData(res);
    } catch {
      toast("Failed to load underlying records", "error");
    }
  }

  async function askQuickQuestion(question: string) {
    if (!activeBusiness || !question.trim() || asking) return;
    setAsking(true);
    setQuickQ(question);
    try {
      const res = await apiFetch<{
        message: {
          content: string;
          metadata?: {
            ai_status?: string;
            provider?: string | null;
            tool_calls?: Array<{ tool: string }>;
            structured?: { summary?: string; evidence?: Array<{ label: string; value: string }> };
          };
        };
      }>(`/businesses/${activeBusiness.id}/assistant/chat`, {
        method: "POST",
        body: JSON.stringify({ message: question.trim() }),
      });
      setQuickAns({
        content: res.message.metadata?.structured?.summary || res.message.content,
        ai_status: res.message.metadata?.ai_status,
        provider: res.message.metadata?.provider,
        tools: (res.message.metadata?.tool_calls || []).map((t) => t.tool),
        evidence: res.message.metadata?.structured?.evidence || [],
      });
    } catch (err) {
      toast(err instanceof Error ? err.message : "Assistant call failed", "error");
    } finally {
      setAsking(false);
    }
  }

  if (!activeBusiness) {
    return (
      <EmptyState
        icon={<Upload className="size-5" />}
        title="No business selected"
        description="Create a business profile from the sidebar to launch your AI Command Centre."
      />
    );
  }

  const currency = activeBusiness.currency || "INR";
  const firstName = user?.full_name?.split(" ")[0] || "Owner";
  const primaryMetric = cc?.overview_metrics?.find((m) => m.key === "revenue");
  const secondaryMetrics = (cc?.overview_metrics || []).filter((m) => m.key !== "revenue");
  const explorerTabs = (cc?.available_charts || []).filter(
    (c) => !["revenue_trend", "revenue_waterfall"].includes(c.id)
  );
  const activeChips: Array<{ col: string; label: string; val: string }> = [];
  Object.entries(selectedFilters).forEach(([col, vals]) => {
    const dimLabel = filterDefs.find((d) => d.column === col)?.label || col;
    vals.forEach((v) => activeChips.push({ col, label: dimLabel, val: v }));
  });

  return (
    <div className="space-y-8 pb-8">
      {/* =====================================================================
          1. EDITORIAL BUSINESS IDENTITY & INTEGRATED PERFORMANCE OVERVIEW
             (Zero generic KPI card row!)
      ===================================================================== */}
      <motion.section
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.3 }}
        className="rounded-3xl border border-[#dce6e0] bg-white overflow-hidden"
      >
        {/* Top identity strip */}
        <div className="px-6 lg:px-8 pt-6 pb-5 border-b border-[#eef3f0] flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-[#10b981]">
                Good day, {firstName}
              </span>
              <span className="text-[#cbd8d2]">·</span>
              <Badge variant="forest">{modules?.industry_label || "Universal BI"}</Badge>
              {activeBusiness.is_synthetic_demo && (
                <Badge variant="amber">Synthetic Demo</Badge>
              )}
            </div>
            <h1 className="text-2xl lg:text-3xl font-semibold tracking-tight text-[#0f3d2e]">
              {activeBusiness.name} <span className="font-normal text-[#6e7f78]">Command Centre</span>
            </h1>
            {cc?.source && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-[#64756e]">
                <span>
                  Analyzing <strong>{cc.source}</strong> · {formatNumber(cc.total_rows_matched)} matched rows
                  {cc.date_range && (
                    <> · Window: <strong>{cc.date_range.start}</strong> → <strong>{cc.date_range.end}</strong></>
                  )}
                </span>
                {cc.sales_sheet_options && cc.sales_sheet_options.length > 1 && (
                  <select
                    aria-label="Switch primary sales dataset"
                    value={selectedSheetId || cc.active_sheet_id || ""}
                    onChange={(e) => {
                      setSelectedSheetId(e.target.value);
                      setSelectedFilters({});
                      setStartDate("");
                      setEndDate("");
                    }}
                    className="rounded-lg border border-[#d6e2dc] bg-[#f6faf8] px-2 py-1 text-[11px] font-medium text-[#0f3d2e] focus:border-[#10b981] focus:outline-none cursor-pointer"
                  >
                    {cc.sales_sheet_options.map((opt) => (
                      <option key={opt.sheet_id} value={opt.sheet_id}>
                        {opt.sheet_name} ({opt.row_count.toLocaleString()} rows{opt.has_cost ? " · Cost/Profit" : " · No Cost"})
                      </option>
                    ))}
                  </select>
                )}
              </div>
            )}
          </div>

          {health && health.health_score !== undefined && (
            <Link
              href="/roadmap"
              className="group flex items-center gap-4 rounded-2xl bg-[#0f3d2e] text-white px-5 py-3.5 transition hover:bg-[#0a2a20] shrink-0"
            >
              <div>
                <p className="text-[10px] uppercase tracking-wider text-emerald-200 font-semibold">
                  Business Health
                </p>
                <p className="text-2xl font-bold tabular-nums leading-tight">
                  {health.health_score}
                  <span className="text-xs font-normal text-emerald-200">/100</span>
                </p>
              </div>
              <div className="h-8 w-px bg-white/15" />
              <div>
                <p className="text-[10px] uppercase tracking-wider text-emerald-200 font-semibold">
                  Est. Opportunity
                </p>
                <p className="text-sm font-semibold text-[#6ee7b7] tabular-nums">
                  +{formatCurrency(health.total_estimated_upside, currency, true)}
                </p>
              </div>
              <ArrowRight className="size-4 text-[#34d399] transition-transform group-hover:translate-x-0.5" />
            </Link>
          )}
        </div>

        {/* Loading / Empty */}
        {loading && !cc ? (
          <div className="p-8"><Skeleton className="h-44" /></div>
        ) : !cc?.has_data ? (
          <div className="p-8">
            <EmptyState
              icon={<Upload className="size-5" />}
              title="Launch your Command Centre in 3 steps"
              description="Upload any CSV, XLSX, or XLS spreadsheet. BizMind automatically discovers columns, charts, product relationships, and actionable insights."
              action={
                <Link href="/datasets">
                  <Button>Upload Your First File <ArrowRight className="size-4" /></Button>
                </Link>
              }
            />
          </div>
        ) : (
          <div className="grid lg:grid-cols-12">
            {/* Editorial Primary Revenue Column */}
            <button
              type="button"
              onClick={() => primaryMetric && setMetricModal(primaryMetric)}
              className="lg:col-span-5 text-left p-6 lg:p-8 border-b lg:border-b-0 lg:border-r border-[#eef3f0] hover:bg-[#f8fbf9] transition cursor-pointer flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-[#5f6f68]">
                    {primaryMetric?.label || "Total Revenue"}
                  </span>
                  {primaryMetric?.delta_pct !== null && primaryMetric?.delta_pct !== undefined && (
                    <Badge variant={primaryMetric.delta_pct >= 0 ? "emerald" : "red"}>
                      {primaryMetric.delta_pct >= 0 ? <ArrowUpRight className="size-3" /> : <ArrowDownRight className="size-3" />}
                      {primaryMetric.delta_pct >= 0 ? "+" : ""}{primaryMetric.delta_pct}% vs prev period
                    </Badge>
                  )}
                </div>
                <p className="text-4xl lg:text-5xl font-bold tracking-tight text-[#0f3d2e] mt-3 tabular-nums">
                  {primaryMetric?.available ? formatCurrency(primaryMetric.value, currency) : "N/A"}
                </p>
                <p className="text-xs text-[#64756e] mt-2 leading-relaxed max-w-sm">
                  {primaryMetric?.available
                    ? primaryMetric.explanation
                    : primaryMetric?.reason}
                </p>
              </div>
              <div className="mt-6 flex items-center justify-between">
                <SparklineMini data={primaryMetric?.sparkline || []} />
                <span className="text-[11px] font-medium text-[#0f3d2e] inline-flex items-center gap-1">
                  Inspect breakdown <ArrowRight className="size-3" />
                </span>
              </div>
            </button>

            {/* Hairline-divided Secondary Editorial Metrics Grid */}
            <div className="lg:col-span-7 grid grid-cols-2 sm:grid-cols-3 divide-x divide-y divide-[#eef3f0]">
              {secondaryMetrics.slice(0, 6).map((m) => (
                <button
                  key={m.key}
                  type="button"
                  onClick={() => setMetricModal(m)}
                  className="text-left p-5 hover:bg-[#f8fbf9] transition cursor-pointer flex flex-col justify-between"
                >
                  <span className="text-[11px] font-medium text-[#64756e]">{m.label}</span>
                  <div className="mt-2">
                    <p className={`text-xl font-semibold tabular-nums tracking-tight ${m.available ? "text-[#18221e]" : "text-[#94a3b8]"}`}>
                      {m.available
                        ? m.is_currency
                          ? formatCurrency(m.value, currency, true)
                          : formatNumber(m.value)
                        : "N/A"}
                    </p>
                    <div className="mt-1 min-h-[16px] flex items-center gap-1.5 text-[10px]">
                      {m.available ? (
                        <>
                          {m.sublabel && <span className="font-medium text-[#047857]">{m.sublabel}</span>}
                          {m.delta_pct !== null && m.delta_pct !== undefined && (
                            <span className={m.delta_pct >= 0 ? "text-[#10b981] font-semibold" : "text-red-600 font-semibold"}>
                              {m.delta_pct >= 0 ? "+" : ""}{m.delta_pct}%
                            </span>
                          )}
                        </>
                      ) : (
                        <span className="text-[#94a3b8] line-clamp-1">{m.reason}</span>
                      )}
                    </div>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}
      </motion.section>

      {cc?.has_data && (
        <>
          {/* Data quality note */}
          {cc.warnings && cc.warnings.length > 0 && (
            <div className="rounded-2xl border border-amber-200 bg-amber-50/70 px-5 py-3 text-xs text-amber-900 flex flex-wrap items-center justify-between gap-2">
              <span>{cc.warnings[0]}</span>
              <Link href="/datasets" className="font-semibold underline hover:text-amber-950 whitespace-nowrap">
                Clean Data →
              </Link>
            </div>
          )}

          {/* =================================================================
              2. UNIVERSAL DYNAMIC FILTER TOOLBAR (Zero hardcoded filters!)
          ================================================================= */}
          <section className="rounded-2xl border border-[#e2eae5] bg-white px-4 py-3 space-y-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#0f3d2e] pr-1">
                <Filter className="size-3.5" /> Explore Filters
              </div>
              <div className="flex items-center gap-1 rounded-xl border border-[#dce6e0] bg-[#fafcfb] px-2 h-8">
                <Calendar className="size-3 text-[#6e7f78]" />
                <input
                  type="date"
                  aria-label="Start date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="bg-transparent text-[11px] focus:outline-none w-[112px]"
                />
                <span className="text-[#94a3b8] text-[10px]">→</span>
                <input
                  type="date"
                  aria-label="End date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="bg-transparent text-[11px] focus:outline-none w-[112px]"
                />
              </div>
              <Select
                aria-label="Time granularity"
                value={granularity}
                onChange={(e) => setGranularity(e.target.value as "daily" | "weekly" | "monthly")}
                className="h-8 text-xs px-2.5"
              >
                <option value="daily">Daily</option>
                <option value="weekly">Weekly</option>
                <option value="monthly">Monthly</option>
              </Select>

              {/* Dynamic dimension multi-select pills */}
              {filterDefs.slice(0, 5).map((dim) => {
                const count = (selectedFilters[dim.column] || []).length;
                const isOpen = openDimMenu === dim.column;
                return (
                  <div key={dim.column} className="relative">
                    <button
                      type="button"
                      onClick={() => {
                        setOpenDimMenu(isOpen ? null : dim.column);
                        setDimSearch("");
                      }}
                      className={`inline-flex items-center gap-1.5 h-8 rounded-xl border px-3 text-xs font-medium cursor-pointer transition ${
                        count > 0
                          ? "border-[#10b981] bg-[#ecfdf5] text-[#047857]"
                          : "border-[#dce6e0] bg-white text-[#42524b] hover:bg-[#f4f8f6]"
                      }`}
                    >
                      {dim.label}
                      {count > 0 && <span className="rounded-full bg-[#0f3d2e] text-white px-1.5 text-[10px]">{count}</span>}
                    </button>
                    {isOpen && (
                      <div className="absolute left-0 top-10 z-40 w-60 rounded-2xl border border-[#dce6e0] bg-white p-2.5 shadow-xl">
                        <Input
                          placeholder={`Search ${dim.label}...`}
                          value={dimSearch}
                          onChange={(e) => setDimSearch(e.target.value)}
                          className="h-8 text-xs mb-2"
                        />
                        <div className="max-h-48 overflow-y-auto space-y-0.5">
                          {dim.options
                            .filter((o) => o.value.toLowerCase().includes(dimSearch.toLowerCase()))
                            .slice(0, 25)
                            .map((o) => {
                              const checked = (selectedFilters[dim.column] || []).includes(o.value);
                              return (
                                <label
                                  key={o.value}
                                  className="flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-xs hover:bg-[#f4f8f6] cursor-pointer"
                                >
                                  <span className="flex items-center gap-2 min-w-0">
                                    <input
                                      type="checkbox"
                                      checked={checked}
                                      onChange={() => toggleFilterValue(dim.column, o.value)}
                                      className="accent-[#0f3d2e]"
                                    />
                                    <span className="truncate text-[#18221e]">{o.value}</span>
                                  </span>
                                  <span className="text-[10px] text-[#7c8e86] font-mono">{o.count}</span>
                                </label>
                              );
                            })}
                        </div>
                        <div className="flex justify-end pt-2 border-t border-[#eef3f0] mt-2">
                          <Button size="sm" variant="ghost" onClick={() => setOpenDimMenu(null)}>Done</Button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}

              {(activeChips.length > 0 || startDate || endDate) && (
                <Button variant="ghost" size="sm" onClick={clearAllFilters}>
                  <RotateCcw className="size-3" /> Clear All
                </Button>
              )}
            </div>

            {activeChips.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {activeChips.map((chip) => (
                  <button
                    key={`${chip.col}-${chip.val}`}
                    type="button"
                    onClick={() => toggleFilterValue(chip.col, chip.val)}
                    className="inline-flex items-center gap-1 rounded-full bg-[#0f3d2e] text-white px-2.5 py-0.5 text-[11px] font-medium cursor-pointer"
                  >
                    {chip.label}: {chip.val} <X className="size-3" />
                  </button>
                ))}
              </div>
            )}
          </section>

          {/* =================================================================
              3. SPLIT PERFORMANCE THEATRE (Trend/Cumulative + Waterfall)
          ================================================================= */}
          <section className="grid lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 rounded-3xl border border-[#e2eae5] bg-white p-6">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
                <div>
                  <h2 className="text-base font-semibold text-[#0f3d2e]">
                    {trendMode === "cumulative" ? "Cumulative Revenue Trajectory" : `Revenue & Profit Trajectory (${granularity})`}
                  </h2>
                  <p className="text-xs text-[#6e7f78]">Click any point to inspect underlying transactions</p>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="flex rounded-lg bg-[#f1f6f3] p-0.5 text-[11px]">
                    <button
                      type="button"
                      onClick={() => setTrendMode("period")}
                      className={`rounded-md px-2.5 py-1 font-medium cursor-pointer ${trendMode === "period" ? "bg-white text-[#0f3d2e] shadow-sm" : "text-[#5f6f68]"}`}
                    >
                      Period
                    </button>
                    <button
                      type="button"
                      onClick={() => setTrendMode("cumulative")}
                      className={`rounded-md px-2.5 py-1 font-medium cursor-pointer ${trendMode === "cumulative" ? "bg-white text-[#0f3d2e] shadow-sm" : "text-[#5f6f68]"}`}
                    >
                      Cumulative
                    </button>
                  </div>
                  {cc.trends && cc.trends.length > 0 && (
                    <Button variant="ghost" size="sm" aria-label="Export trend CSV" onClick={() => downloadCsv(`${activeBusiness.name}_trend.csv`, cc.trends || [])}>
                      <Download className="size-3.5" />
                    </Button>
                  )}
                </div>
              </div>
              <div className="h-[290px] w-full">
                {cc.trends && cc.trends.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart
                      data={cc.trends}
                      onClick={(e) => {
                        const label = e && "activeLabel" in e ? e.activeLabel : undefined;
                        if (label) openRecordsDrillDown("date", String(label), `Records for ${label}`);
                      }}
                    >
                      <defs>
                        <linearGradient id="ccRev" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#0f3d2e" stopOpacity={0.18} />
                          <stop offset="95%" stopColor="#0f3d2e" stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
                      <XAxis dataKey="period" tick={{ fontSize: 10.5, fill: "#64756e" }} tickLine={false} axisLine={false} minTickGap={22} />
                      <YAxis tick={{ fontSize: 11, fill: "#64756e" }} tickLine={false} axisLine={false} tickFormatter={(v) => formatCurrency(v, currency, true)} />
                      <Tooltip formatter={(val: unknown) => formatCurrency(Number(val), currency)} contentStyle={{ borderRadius: 12, border: "1px solid #e5ece8", fontSize: 12 }} />
                      <Area
                        type="monotone"
                        dataKey={trendMode === "cumulative" ? "cumulative_revenue" : "revenue"}
                        stroke="#0f3d2e"
                        strokeWidth={2.2}
                        fill="url(#ccRev)"
                      />
                      {trendMode === "period" && cc.trends.some((t) => t.gross_profit !== null && t.gross_profit !== undefined) && (
                        <Area type="monotone" dataKey="gross_profit" stroke="#10b981" strokeWidth={1.8} fill="#10b981" fillOpacity={0.08} />
                      )}
                    </AreaChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="h-full flex items-center justify-center text-xs text-[#6e7f78]">
                    Map a Date column to visualize time trends.
                  </div>
                )}
              </div>
            </div>

            <div className="lg:col-span-5 rounded-3xl border border-[#e2eae5] bg-white p-6">
              <div className="mb-4">
                <h2 className="text-base font-semibold text-[#0f3d2e]">Revenue → Profit Waterfall</h2>
                <p className="text-xs text-[#6e7f78]">How every rupee of sales converts into bottom-line profit</p>
              </div>
              {cc.waterfall && cc.waterfall.length >= 3 ? (
                <WaterfallChartView data={cc.waterfall} currency={currency} />
              ) : (
                <div className="h-[290px] flex items-center justify-center text-center text-xs text-[#6e7f78] px-4">
                  Upload Purchase Cost / COGS and Expenses sheets to unlock the Revenue → Profit Waterfall breakdown.
                </div>
              )}
            </div>
          </section>

          {/* =================================================================
              4. DYNAMIC DATA-DRIVEN CHART EXPLORER
          ================================================================= */}
          {explorerTabs.length > 0 && (
            <section className="rounded-3xl border border-[#e2eae5] bg-white p-6 space-y-5">
              <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold tracking-tight text-[#0f3d2e]">
                    Interactive Data Explorer
                  </h2>
                  <p className="text-xs text-[#6e7f78]">
                    Visualizations automatically generated from the actual columns present in your uploaded dataset
                  </p>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {explorerTabs.map((tab) => (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setActiveChartId(tab.id)}
                      className={`rounded-xl px-3 py-1.5 text-xs font-medium cursor-pointer transition ${
                        activeChartId === tab.id
                          ? "bg-[#0f3d2e] text-white shadow-sm"
                          : "bg-[#f4f8f6] text-[#42524b] hover:bg-[#e6f0eb]"
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="pt-1">
                {activeChartId === "category_treemap" && cc.category_treemap && (
                  <TreemapChartView
                    data={cc.category_treemap}
                    currency={currency}
                    onSelect={(name) => openRecordsDrillDown("category", name, `Category: ${name}`)}
                  />
                )}
                {activeChartId === "expense_treemap" && cc.expense_treemap && (
                  <TreemapChartView
                    data={cc.expense_treemap}
                    currency={currency}
                    onSelect={(name) => openRecordsDrillDown("expense_category", name, `Expense: ${name}`)}
                  />
                )}
                {activeChartId === "pareto_products" && cc.pareto_products && (
                  <ParetoChartView
                    data={cc.pareto_products}
                    currency={currency}
                    onSelectProduct={(p) => openRecordsDrillDown("product", p, `Product: ${p}`)}
                  />
                )}
                {activeChartId === "price_volume_scatter" && cc.price_volume_scatter && (
                  <PriceVolumeBubbleView
                    data={cc.price_volume_scatter}
                    currency={currency}
                    onSelectProduct={(p) => openRecordsDrillDown("product", p, `Product: ${p}`)}
                  />
                )}
                {activeChartId === "weekday_heatmap" && cc.weekday_heatmap && cc.weekday_summary && (
                  <ActivityHeatmapView
                    heatmap={cc.weekday_heatmap}
                    weekdaySummary={cc.weekday_summary}
                    currency={currency}
                  />
                )}
                {activeChartId === "variant_matrix" && cc.variant_matrix && (
                  <div className="h-[280px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={cc.variant_matrix}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
                        <XAxis dataKey="variant" tick={{ fontSize: 10, fill: "#475569" }} />
                        <YAxis tick={{ fontSize: 11, fill: "#64756e" }} tickFormatter={(v) => formatCurrency(v, currency, true)} />
                        <Tooltip formatter={(v: unknown) => formatCurrency(Number(v), currency)} />
                        <Bar dataKey="revenue" fill="#10b981" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
                {activeChartId === "customer_segments" && cc.customer_snapshot && (
                  <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
                    {cc.customer_snapshot.segments.map((s) => (
                      <div key={s.segment} className="rounded-2xl border border-[#e5ece8] bg-[#fafcfb] p-4">
                        <p className="text-xs font-semibold text-[#0f3d2e]">{s.segment}</p>
                        <p className="text-2xl font-bold text-[#18221e] mt-1">{s.customers}</p>
                        <p className="text-[11px] text-[#6e7f78] mt-1">
                          {formatCurrency(s.revenue, currency, true)} ({s.revenue_share_pct}% rev)
                        </p>
                      </div>
                    ))}
                  </div>
                )}
                {activeChartId === "stock_risk_matrix" && cc.inventory_snapshot && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead className="border-b border-[#eef3f0] text-left text-[10px] uppercase tracking-wider text-[#6e7f78]">
                        <tr>
                          <th className="py-2">Item</th>
                          <th className="py-2 text-right">Stock</th>
                          <th className="py-2 text-right">Reorder At</th>
                          <th className="py-2 text-right">Days Left</th>
                          <th className="py-2 text-right">Status</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#f2f6f4]">
                        {cc.inventory_snapshot.items.map((it) => (
                          <tr key={it.item}>
                            <td className="py-2 font-medium text-[#18221e]">{it.item}</td>
                            <td className="py-2 text-right font-mono">{it.current_stock}</td>
                            <td className="py-2 text-right font-mono">{it.reorder_point}</td>
                            <td className="py-2 text-right font-mono">{it.days_of_stock_remaining ?? "—"}</td>
                            <td className="py-2 text-right">
                              <Badge variant={it.status === "stockout_risk" ? "red" : it.status === "overstock_risk" ? "amber" : "emerald"}>
                                {it.status.replace("_", " ")}
                              </Badge>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {activeChartId === "production_efficiency" && cc.production_trend && (
                  <div className="h-[280px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={cc.production_trend}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
                        <XAxis dataKey="period" tick={{ fontSize: 11, fill: "#64756e" }} />
                        <YAxis tick={{ fontSize: 11, fill: "#64756e" }} />
                        <Tooltip />
                        <Bar dataKey="output" name="Good Output" fill="#0f3d2e" radius={[6, 6, 0, 0]} />
                        <Bar dataKey="scrap" name="Scrap / Waste" fill="#f59e0b" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </section>
          )}

          {/* =================================================================
              5. "WHAT IS HAPPENING IN YOUR BUSINESS?" (AI Discovery Strip)
          ================================================================= */}
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Lightbulb className="size-5 text-[#10b981]" />
                <h2 className="text-lg font-semibold tracking-tight text-[#0f3d2e]">
                  What Is Happening in Your Business?
                </h2>
                {insightsData?.ai_status === "ok" && (
                  <Badge variant="emerald">
                    <Sparkles className="size-3" /> {insightsData.provider?.toUpperCase()}
                  </Badge>
                )}
              </div>
              <Link href="/insights" className="text-xs font-semibold text-[#0f3d2e] hover:text-[#10b981] inline-flex items-center gap-1">
                All insights <ArrowRight className="size-3.5" />
              </Link>
            </div>
            {insightsData?.executive_summary && (
              <p className="text-sm text-[#334155] leading-relaxed border-l-3 border-[#10b981] pl-4 py-1 bg-[#f5fbf8] rounded-r-xl">
                {insightsData.executive_summary}
              </p>
            )}
            <div className="grid md:grid-cols-3 gap-4">
              {(insightsData?.insights || []).slice(0, 3).map((ins) => (
                <div key={ins.id} className="rounded-2xl border border-[#e5ece8] bg-white p-5 flex flex-col justify-between space-y-3">
                  <div>
                    <div className="flex items-center gap-2 mb-2">
                      <Badge variant={ins.priority === "high" ? "red" : ins.priority === "medium" ? "amber" : "neutral"}>
                        {ins.priority}
                      </Badge>
                      <span className="text-[11px] text-[#6e7f78]">{ins.category}</span>
                    </div>
                    <h3 className="text-sm font-semibold text-[#18221e] leading-snug">{ins.title}</h3>
                    <p className="text-xs text-[#5f6f68] mt-1.5 leading-relaxed">{ins.explanation}</p>
                  </div>
                  <p className="text-[11px] font-medium text-[#0f3d2e] pt-2 border-t border-[#f0f5f2]">
                    Next: {ins.recommended_action}
                  </p>
                </div>
              ))}
            </div>
          </section>

          {/* =================================================================
              6. "PRODUCTS PEOPLE BUY TOGETHER" (Market Basket Analysis)
          ================================================================= */}
          <MarketBasketSection businessId={activeBusiness.id} />

          {/* =================================================================
              7. SPLIT STRATEGY: BUSINESS QUESTION EXPLORER + COMPACT WHAT-IF
          ================================================================= */}
          <section className="grid lg:grid-cols-12 gap-6">
            {/* Business Question Explorer (Reuses real AI Assistant & Tools) */}
            <div className="lg:col-span-7 rounded-3xl border border-[#e2eae5] bg-white p-6 flex flex-col justify-between space-y-4">
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="inline-flex size-8 items-center justify-center rounded-xl bg-[#0f3d2e] text-[#34d399]">
                      <Bot className="size-4" />
                    </span>
                    <div>
                      <h2 className="text-base font-semibold text-[#0f3d2e]">Ask Anything About Your Business</h2>
                      <p className="text-[11px] text-[#6e7f78]">Uses real Python tool-calling & active AI provider</p>
                    </div>
                  </div>
                  <Link href="/assistant" className="text-xs font-medium text-[#0f3d2e] hover:text-[#10b981]">
                    Full chat →
                  </Link>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {[
                    "Which products generate the highest profit?",
                    "What should I reorder this week?",
                    "Which customers are not returning?",
                    "Why did my profit change?",
                  ].map((q) => (
                    <button
                      key={q}
                      type="button"
                      onClick={() => askQuickQuestion(q)}
                      className="rounded-xl border border-[#dce6e0] bg-[#f8fbf9] px-3 py-1.5 text-[11px] font-medium text-[#0f3d2e] hover:bg-[#ecfdf5] hover:border-[#10b981] cursor-pointer transition"
                    >
                      {q}
                    </button>
                  ))}
                </div>

                {asking ? (
                  <Skeleton className="h-24" />
                ) : quickAns ? (
                  <div className="rounded-2xl border border-[#e5ece8] bg-[#f9fbfa] p-4 space-y-2.5">
                    <p className="text-xs text-[#18221e] leading-relaxed">{quickAns.content}</p>
                    {quickAns.evidence && quickAns.evidence.length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {quickAns.evidence.slice(0, 4).map((e, i) => (
                          <span key={i} className="rounded-lg bg-white border border-[#dce6e0] px-2 py-0.5 text-[10px] font-mono text-[#0f3d2e]">
                            {e.label}: <strong>{e.value}</strong>
                          </span>
                        ))}
                      </div>
                    )}
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      {quickAns.ai_status === "ok" && quickAns.provider && (
                        <Badge variant="emerald" className="text-[10px]">{quickAns.provider.toUpperCase()}</Badge>
                      )}
                      {quickAns.ai_status === "unconfigured" && <Badge variant="amber" className="text-[10px]">API Key Not Configured</Badge>}
                      {quickAns.ai_status === "error" && <Badge variant="red" className="text-[10px]">Provider Error</Badge>}
                      {(quickAns.tools || []).map((t, i) => (
                        <Badge key={i} variant="forest" className="text-[10px] font-mono">
                          <Wrench className="size-2.5" /> {t}()
                        </Badge>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  askQuickQuestion(quickQ);
                }}
                className="flex items-center gap-2"
              >
                <Input
                  aria-label="Ask a business question"
                  placeholder="Ask about profit, inventory, customers, or trends..."
                  value={quickQ}
                  onChange={(e) => setQuickQ(e.target.value)}
                  className="flex-1 h-10"
                />
                <Button type="submit" loading={asking} disabled={!quickQ.trim()}>
                  <Send className="size-4" /> Ask
                </Button>
              </form>
            </div>

            {/* Compact What-If Business Simulator */}
            <div className="lg:col-span-5 rounded-3xl border border-[#e2eae5] bg-white p-6 space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Sliders className="size-4 text-[#0f3d2e]" />
                  <h2 className="text-base font-semibold text-[#0f3d2e]">Quick What-If Explorer</h2>
                </div>
                <Link href="/simulator" className="text-xs font-medium text-[#0f3d2e] hover:text-[#10b981]">
                  Save plans →
                </Link>
              </div>
              <div className="space-y-3 text-xs">
                {[
                  { key: "price" as const, label: "Selling Price", min: -20, max: 30 },
                  { key: "volume" as const, label: "Sales Volume", min: -30, max: 40 },
                  { key: "cost" as const, label: "Direct Product Cost", min: -25, max: 25 },
                  { key: "expense" as const, label: "Running Expenses", min: -40, max: 30 },
                ].map((s) => (
                  <div key={s.key}>
                    <div className="flex justify-between mb-1">
                      <span className="text-[#42524b] font-medium">{s.label}</span>
                      <span className="font-mono font-semibold text-[#0f3d2e]">
                        {sim[s.key] > 0 ? "+" : ""}{sim[s.key]}%
                      </span>
                    </div>
                    <input
                      type="range"
                      min={s.min}
                      max={s.max}
                      value={sim[s.key]}
                      aria-label={s.label}
                      onChange={(e) => setSim((prev) => ({ ...prev, [s.key]: Number(e.target.value) }))}
                      className="w-full accent-[#0f3d2e] cursor-pointer"
                    />
                  </div>
                ))}
              </div>
              {simOut && (
                <div className="rounded-2xl bg-[#f4f8f6] border border-[#dce6e0] p-4 flex items-center justify-between">
                  <div>
                    <p className="text-[10px] uppercase tracking-wider text-[#6e7f78]">Projected Net Profit</p>
                    <p className="text-xl font-bold text-[#0f3d2e] tabular-nums">
                      {formatCurrency(simOut.projected.net_profit, currency)}
                    </p>
                    <p className="text-[10px] text-[#64756e]">
                      Scenario only · Margin {simOut.projected.profit_margin_pct}%
                    </p>
                  </div>
                  <Badge variant={simOut.deltas.profit_delta >= 0 ? "emerald" : "red"}>
                    {simOut.deltas.profit_delta >= 0 ? "+" : ""}{formatCurrency(simOut.deltas.profit_delta, currency, true)}
                  </Badge>
                </div>
              )}
            </div>
          </section>
        </>
      )}

      {/* Metric Drill-Down Modal */}
      <Modal
        open={!!metricModal}
        onClose={() => setMetricModal(null)}
        title={metricModal?.label || ""}
        subtitle="Plain-English explanation & period comparison"
        maxWidth="max-w-lg"
      >
        {metricModal && (
          <div className="space-y-4 text-sm">
            <p className="text-4xl font-bold text-[#0f3d2e] tabular-nums">
              {metricModal.available
                ? metricModal.is_currency
                  ? formatCurrency(metricModal.value, currency)
                  : formatNumber(metricModal.value)
                : "Unavailable"}
            </p>
            <p className="text-xs text-[#42524b] leading-relaxed">
              {metricModal.available ? metricModal.explanation : metricModal.reason}
            </p>
            {metricModal.previous_value !== null && metricModal.previous_value !== undefined && (
              <div className="rounded-xl bg-[#f7faf8] border border-[#e5ece8] p-3 text-xs flex items-center justify-between">
                <span className="text-[#5f6f68]">Previous equivalent period</span>
                <strong className="font-mono text-[#18221e]">
                  {metricModal.is_currency ? formatCurrency(metricModal.previous_value, currency) : formatNumber(metricModal.previous_value)}
                </strong>
              </div>
            )}
            {metricModal.sparkline.length >= 2 && (
              <div className="h-32 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={metricModal.sparkline}>
                    <Area type="monotone" dataKey="v" stroke="#0f3d2e" fill="#10b981" fillOpacity={0.16} strokeWidth={2} />
                    <Tooltip formatter={(v: unknown) => (metricModal.is_currency ? formatCurrency(Number(v), currency) : formatNumber(Number(v)))} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <Link href="/roadmap">
                <Button variant="secondary" size="sm">
                  <Target className="size-3.5" /> See Action Plan
                </Button>
              </Link>
              <Button size="sm" onClick={() => setMetricModal(null)}>Close</Button>
            </div>
          </div>
        )}
      </Modal>

      {/* Underlying Records Drill-Down Modal */}
      <Modal
        open={drillOpen}
        onClose={() => setDrillOpen(false)}
        title={drillTitle}
        subtitle={drillData?.source ? `Source: ${drillData.source} · ${drillData.total_matched} matching record(s)` : undefined}
        maxWidth="max-w-5xl"
      >
        {drillData?.rows.length ? (
          <div className="space-y-3">
            <div className="flex justify-end">
              <Button variant="secondary" size="sm" onClick={() => downloadCsv(`${drillTitle.replace(/\W+/g, "_")}.csv`, drillData.rows)}>
                <Download className="size-3.5" /> Export CSV
              </Button>
            </div>
            <div className="overflow-x-auto rounded-xl border border-[#e5ece8]">
              <table className="w-full text-xs">
                <thead className="bg-[#f4f8f6] text-left text-[#42524b]">
                  <tr>
                    {drillData.columns.map((c) => <th key={c} className="px-3 py-2 font-semibold whitespace-nowrap">{c}</th>)}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eef3f0]">
                  {drillData.rows.map((r, i) => (
                    <tr key={i}>
                      {drillData.columns.map((c) => <td key={c} className="px-3 py-2 whitespace-nowrap text-[#334155]">{String(r[c] ?? "—")}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <p className="text-sm text-[#6e7f78]">No matching records found.</p>
        )}
      </Modal>
    </div>
  );
}
