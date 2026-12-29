"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  HelpCircle,
  Layers,
  Lightbulb,
  Network,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  ShoppingBasket,
  SlidersHorizontal,
  Sparkles,
  Store,
  Table2,
  Tag,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { apiFetch } from "@/lib/api";
import { Badge, Button, Modal, Skeleton } from "@/components/ui";

interface SheetOption {
  sheet_id: string;
  filename: string;
  sheet_name: string;
  label: string;
  row_count: number;
  txn_col: string;
  prod_col: string;
  has_names: boolean;
}

interface BasketRule {
  id: string;
  product_a_key?: string;
  product_b_key?: string;
  product_a: string;
  product_b: string;
  category_a?: string | null;
  category_b?: string | null;
  together_count: number;
  product_a_count: number;
  product_b_count: number;
  support_pct: number;
  confidence_pct: number;
  lift: number;
  strength: "strong" | "moderate" | "emerging";
  sample_transactions: string[];
  recommendation: string;
}

interface BasketNode {
  id: string;
  label: string;
  full_name: string;
  category?: string;
  frequency: number;
  connections: number;
  related?: string[];
}

interface BasketEdge {
  source: string;
  target: string;
  together_count: number;
  support_pct: number;
  confidence_pct: number;
  lift: number;
  rule_id: string;
}

interface SmartSuggestion {
  id: string;
  rule_id: string;
  headline: string;
  product_a: string;
  product_b: string;
  category_a?: string | null;
  category_b?: string | null;
  explanation: string;
  support_pct: number;
  confidence_pct: number;
  lift: number;
  together_count: number;
  strength: "strong" | "moderate" | "emerging";
  recommended_action: string;
  actions: string[];
}

interface BasketResponse {
  available: boolean;
  reason?: string;
  missing_requirements?: string[];
  sheet_options?: SheetOption[];
  active_sheet_id?: string;
  source?: string;
  label_source?: string;
  product_names_resolved?: boolean;
  unresolved_product_count?: number;
  algorithm?: string;
  total_transactions?: number;
  multi_item_baskets?: number;
  unique_products?: number;
  sampled_recent_25k?: boolean;
  available_categories?: string[];
  total_rules_found?: number;
  note?: string;
  rules: BasketRule[];
  nodes: BasketNode[];
  edges: BasketEdge[];
  smart_suggestions?: SmartSuggestion[];
  default_narrative?: string;
}

interface BasketInsight {
  ai_status: "ok" | "unconfigured" | "error" | "no_data";
  provider?: string | null;
  model?: string | null;
  latency_ms?: number;
  headline: string;
  narrative: string;
  tips: string[];
  error?: string;
}

interface ComboDetail {
  found: boolean;
  reason?: string;
  source?: string;
  total_transactions?: number;
  combination?: BasketRule;
  statistical_explanation?: string;
  merchandising_actions?: string[];
  related_combinations?: BasketRule[];
}

// Refined editorial palette for dynamic category coloring (never hardcoded to specific category names)
const CATEGORY_PALETTE = [
  { fill: "#0f3d2e", soft: "#ecfdf5", text: "#065f46", border: "#a7f3d0" },
  { fill: "#0d9488", soft: "#f0fdfa", text: "#115e59", border: "#99f6e4" },
  { fill: "#2563eb", soft: "#eff6ff", text: "#1e40af", border: "#bfdbfe" },
  { fill: "#d97706", soft: "#fffbeb", text: "#92400e", border: "#fde68a" },
  { fill: "#7c3aed", soft: "#f5f3ff", text: "#5b21b6", border: "#ddd6fe" },
  { fill: "#e11d48", soft: "#fff1f2", text: "#9f1239", border: "#fecdd3" },
  { fill: "#059669", soft: "#ecfdf5", text: "#047857", border: "#6ee7b7" },
  { fill: "#475569", soft: "#f8fafc", text: "#334155", border: "#cbd5e1" },
];

function getInitials(name: string): string {
  const words = name
    .replace(/[^a-zA-Z0-9\s]/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (words.length === 0) return "?";
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase();
  return (words[0][0] + words[1][0]).toUpperCase();
}

function truncateText(text: string, maxLen = 22): string {
  if (text.length <= maxLen) return text;
  return text.slice(0, maxLen - 1).trimEnd() + "…";
}

function strengthLabel(strength: BasketRule["strength"]): { text: string; variant: "emerald" | "forest" | "neutral" } {
  if (strength === "strong") return { text: "Strong Match", variant: "emerald" };
  if (strength === "moderate") return { text: "Good Match", variant: "forest" };
  return { text: "Emerging", variant: "neutral" };
}

export function MarketBasketSection({ businessId }: { businessId: string }) {
  const [data, setData] = useState<BasketResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState<"network" | "table">("network");

  // Sheet switcher & filters
  const [selectedSheetId, setSelectedSheetId] = useState<string>("");
  const [minLift, setMinLift] = useState(1.1);
  const [minConf, setMinConf] = useState(0.08);
  const [minSupport, setMinSupport] = useState(0.005);
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [showFilters, setShowFilters] = useState(false);
  const [showMetricsHelp, setShowMetricsHelp] = useState(false);

  // AI "What We Discovered" insight state
  const [insight, setInsight] = useState<BasketInsight | null>(null);
  const [insightLoading, setInsightLoading] = useState(false);

  // Interactive network graph state
  const [hoveredNode, setHoveredNode] = useState<string | null>(null);
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{ active: boolean; startX: number; startY: number; origX: number; origY: number }>({
    active: false,
    startX: 0,
    startY: 0,
    origX: 0,
    origY: 0,
  });

  // Detail modal state
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detail, setDetail] = useState<ComboDetail | null>(null);

  // Debounce product name search
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(searchInput.trim()), 250);
    return () => clearTimeout(t);
  }, [searchInput]);

  // Reset sheet selection when business changes
  useEffect(() => {
    setSelectedSheetId("");
    setSelectedCategory("all");
    setSearchInput("");
    setDebouncedSearch("");
    setInsight(null);
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, [businessId]);

  // Fetch Market Basket data
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const qs = new URLSearchParams({
      min_support: String(minSupport),
      min_confidence: String(minConf),
      min_lift: String(minLift),
      max_rules: "36",
    });
    if (selectedSheetId) qs.set("sheet_id", selectedSheetId);
    if (selectedCategory && selectedCategory !== "all") qs.set("category", selectedCategory);
    if (debouncedSearch) qs.set("search", debouncedSearch);

    apiFetch<BasketResponse>(`/businesses/${businessId}/analytics/market-basket?${qs.toString()}`)
      .then((res) => {
        if (cancelled) return;
        setData(res);
        if (!selectedSheetId && res.active_sheet_id) {
          setSelectedSheetId(res.active_sheet_id);
        }
      })
      .catch(() => {
        if (!cancelled) setData(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [businessId, selectedSheetId, minLift, minConf, minSupport, selectedCategory, debouncedSearch]);

  // Fetch AI narrative asynchronously when sheet changes
  const fetchInsight = useCallback(
    async (sheetId?: string) => {
      setInsightLoading(true);
      try {
        const qs = new URLSearchParams();
        if (sheetId) qs.set("sheet_id", sheetId);
        const q = qs.toString();
        const res = await apiFetch<BasketInsight>(
          `/businesses/${businessId}/analytics/market-basket/insight${q ? `?${q}` : ""}`
        );
        setInsight(res);
      } catch {
        setInsight(null);
      } finally {
        setInsightLoading(false);
      }
    },
    [businessId]
  );

  useEffect(() => {
    if (!data?.available || !data.active_sheet_id) return;
    fetchInsight(data.active_sheet_id);
  }, [data?.available, data?.active_sheet_id, fetchInsight]);

  async function openDetail(pa: string, pb: string) {
    setDetailOpen(true);
    setDetailLoading(true);
    try {
      const qs = new URLSearchParams({ product_a: pa, product_b: pb });
      const activeSheet = selectedSheetId || data?.active_sheet_id;
      if (activeSheet) qs.set("sheet_id", activeSheet);
      const res = await apiFetch<ComboDetail>(
        `/businesses/${businessId}/analytics/market-basket/detail?${qs.toString()}`
      );
      setDetail(res);
    } catch {
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }

  function resetFilters() {
    setMinLift(1.1);
    setMinConf(0.08);
    setMinSupport(0.005);
    setSelectedCategory("all");
    setSearchInput("");
    setDebouncedSearch("");
  }

  const hasCustomFilters =
    minLift !== 1.1 ||
    minConf !== 0.08 ||
    minSupport !== 0.005 ||
    selectedCategory !== "all" ||
    debouncedSearch !== "";

  // Map dynamic categories to consistent colors
  const categoryColorMap = useMemo(() => {
    const map: Record<string, (typeof CATEGORY_PALETTE)[number]> = {};
    const cats = new Set<string>(data?.available_categories || []);
    (data?.nodes || []).forEach((n) => {
      if (n.category) cats.add(n.category);
    });
    Array.from(cats)
      .sort()
      .forEach((cat, idx) => {
        map[cat] = CATEGORY_PALETTE[idx % CATEGORY_PALETTE.length];
      });
    return map;
  }, [data?.available_categories, data?.nodes]);

  const getColorForCategory = useCallback(
    (cat?: string | null) => {
      if (cat && categoryColorMap[cat]) return categoryColorMap[cat];
      return CATEGORY_PALETTE[0];
    },
    [categoryColorMap]
  );

  // Network graph geometry with spacious margin for collision-free product labels
  const svgWidth = 720;
  const svgHeight = 450;
  const cx = svgWidth / 2;
  const cy = svgHeight / 2;
  const radius = 148;
  const nodes = useMemo(() => data?.nodes || [], [data?.nodes]);
  const edges = useMemo(() => data?.edges || [], [data?.edges]);

  const maxFreq = useMemo(() => Math.max(1, ...nodes.map((n) => n.frequency)), [nodes]);
  const minFreq = useMemo(() => Math.min(...nodes.map((n) => n.frequency), maxFreq), [nodes, maxFreq]);

  const nodePositions = useMemo(() => {
    const map: Record<string, { x: number; y: number; angle: number; r: number }> = {};
    nodes.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(nodes.length, 1) - Math.PI / 2;
      const norm = maxFreq === minFreq ? 0.5 : (n.frequency - minFreq) / (maxFreq - minFreq);
      const r = 11 + norm * 12; // 11..23 px radius proportional to frequency
      map[n.id] = {
        x: cx + Math.cos(angle) * radius,
        y: cy + Math.sin(angle) * radius,
        angle,
        r,
      };
    });
    return map;
  }, [nodes, maxFreq, minFreq, cx, cy]);

  const hoveredNodeObj = useMemo(
    () => (hoveredNode ? nodes.find((n) => n.id === hoveredNode) || null : null),
    [hoveredNode, nodes]
  );

  const legendCategories = useMemo(() => {
    const unique = Array.from(new Set(nodes.map((n) => n.category || "General"))).filter(Boolean);
    return unique.slice(0, 8);
  }, [nodes]);

  const handlePointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if ((e.target as HTMLElement).closest("[data-interactive='true']")) return;
    dragRef.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      origX: pan.x,
      origY: pan.y,
    };
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!dragRef.current.active) return;
    setPan({
      x: dragRef.current.origX + (e.clientX - dragRef.current.startX),
      y: dragRef.current.origY + (e.clientY - dragRef.current.startY),
    });
  };

  const handlePointerUp = () => {
    dragRef.current.active = false;
  };

  const smartSuggestions = data?.smart_suggestions || [];

  return (
    <section className="rounded-3xl border border-[#e2eae5] bg-white overflow-hidden">
      {/* Header */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-4 px-6 py-5 border-b border-[#edf3ef]">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex size-9 items-center justify-center rounded-xl bg-[#0f3d2e] text-[#34d399]">
              <ShoppingBasket className="size-4.5" />
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-semibold tracking-tight text-[#0f3d2e]">
                  Products People Buy Together
                </h2>
                <Badge variant="emerald">Market Basket Advisor</Badge>
              </div>
              <p className="text-xs text-[#5f6f68]">
                See which products customers pick up in the same trip and get ready-to-test store placement ideas.
              </p>
            </div>
          </div>
        </div>

        {/* Right Controls: Dataset switcher + Network/Table + Metric Guide */}
        <div className="flex flex-wrap items-center gap-2.5">
          {data?.sheet_options && data.sheet_options.length > 1 && (
            <div className="flex items-center gap-1.5 rounded-xl border border-[#dce6e0] bg-[#f8fbf9] px-2.5 py-1.5 text-xs">
              <Database className="size-3.5 text-[#0f3d2e] shrink-0" />
              <select
                aria-label="Select transaction dataset"
                value={selectedSheetId || data.active_sheet_id || ""}
                onChange={(e) => {
                  setSelectedSheetId(e.target.value);
                  setSelectedCategory("all");
                  setHoveredNode(null);
                  setZoom(1);
                  setPan({ x: 0, y: 0 });
                }}
                className="bg-transparent text-xs font-medium text-[#0f3d2e] focus:outline-none max-w-[210px] truncate cursor-pointer"
              >
                {data.sheet_options.map((opt) => (
                  <option key={opt.sheet_id} value={opt.sheet_id}>
                    {opt.sheet_name} ({opt.row_count.toLocaleString()} rows)
                  </option>
                ))}
              </select>
            </div>
          )}

          {data?.available && (
            <>
              <button
                type="button"
                onClick={() => setShowMetricsHelp((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#dce6e0] bg-white px-2.5 py-1.5 text-xs font-medium text-[#4b5d56] hover:bg-[#f4f8f6] cursor-pointer transition"
              >
                <HelpCircle className="size-3.5 text-[#0f3d2e]" /> Guide
              </button>
              <div className="flex items-center gap-1 rounded-xl bg-[#f1f6f3] p-1">
                <button
                  type="button"
                  onClick={() => setView("network")}
                  className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium cursor-pointer transition ${
                    view === "network" ? "bg-white text-[#0f3d2e] shadow-sm" : "text-[#5f6f68]"
                  }`}
                >
                  <Network className="size-3.5" /> Network
                </button>
                <button
                  type="button"
                  onClick={() => setView("table")}
                  className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium cursor-pointer transition ${
                    view === "table" ? "bg-white text-[#0f3d2e] shadow-sm" : "text-[#5f6f68]"
                  }`}
                >
                  <Table2 className="size-3.5" /> Table
                </button>
              </div>
            </>
          )}
        </div>
      </div>

      {/* Plain-English Guide Strip */}
      {showMetricsHelp && (
        <div className="bg-[#f4faf7] border-b border-[#dff0e8] px-6 py-3 grid sm:grid-cols-3 gap-4 text-xs text-[#284237]">
          <div>
            <p className="font-semibold text-[#0f3d2e]">Support</p>
            <p className="text-[#51665e] mt-0.5">How often both products appear together across all receipts.</p>
          </div>
          <div>
            <p className="font-semibold text-[#0f3d2e]">Confidence</p>
            <p className="text-[#51665e] mt-0.5">When a customer buys Product A, how often they also buy Product B.</p>
          </div>
          <div>
            <p className="font-semibold text-[#0f3d2e]">Lift</p>
            <p className="text-[#51665e] mt-0.5">How much stronger the pairing is than random chance (1.0× = no link).</p>
          </div>
        </div>
      )}

      {/* Search, Category & Metric Filters Bar */}
      {(data?.available || hasCustomFilters) && (
        <div className="border-b border-[#edf3ef] bg-[#fafcfb] px-6 py-3 space-y-3">
          <div className="flex flex-wrap items-center gap-2.5">
            {/* Search Product Name */}
            <div className="relative flex-1 min-w-[200px] max-w-xs">
              <Search className="size-3.5 text-[#7c8e86] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search product name..."
                aria-label="Search product name"
                className="h-8.5 w-full rounded-xl border border-[#dce6e0] bg-white pl-8 pr-7 text-xs text-[#18221e] placeholder:text-[#8ea098] focus:border-[#10b981] focus:outline-none"
              />
              {searchInput && (
                <button
                  type="button"
                  aria-label="Clear search"
                  onClick={() => setSearchInput("")}
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-[#7c8e86] hover:text-[#0f3d2e] cursor-pointer"
                >
                  <X className="size-3.5" />
                </button>
              )}
            </div>

            {/* Category Dropdown */}
            {data?.available_categories && data.available_categories.length > 0 && (
              <div className="flex items-center gap-1.5 rounded-xl border border-[#dce6e0] bg-white px-2.5 h-8.5">
                <Tag className="size-3.5 text-[#0f3d2e]" />
                <select
                  aria-label="Filter by product category"
                  value={selectedCategory}
                  onChange={(e) => setSelectedCategory(e.target.value)}
                  className="bg-transparent text-xs font-medium text-[#18221e] focus:outline-none cursor-pointer"
                >
                  <option value="all">All Categories</option>
                  {data.available_categories.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Quick Min Lift Control */}
            <div className="flex items-center gap-2 text-[11px] text-[#54655e] bg-white border border-[#dce6e0] rounded-xl px-3 h-8.5">
              <span>Min Lift</span>
              <input
                type="range"
                min="1.0"
                max="4.0"
                step="0.1"
                value={minLift}
                aria-label="Minimum lift threshold"
                onChange={(e) => setMinLift(Number(e.target.value))}
                className="w-16 accent-[#0f3d2e] cursor-pointer"
              />
              <span className="font-mono font-semibold text-[#0f3d2e] w-7">{minLift.toFixed(1)}×</span>
            </div>

            <button
              type="button"
              onClick={() => setShowFilters((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 h-8.5 text-xs font-medium cursor-pointer transition ${
                showFilters
                  ? "border-[#0f3d2e] bg-[#0f3d2e] text-white"
                  : "border-[#dce6e0] bg-white text-[#4b5d56] hover:bg-[#f1f6f3]"
              }`}
            >
              <SlidersHorizontal className="size-3.5" /> More Filters
            </button>

            {hasCustomFilters && (
              <button
                type="button"
                onClick={resetFilters}
                className="inline-flex items-center gap-1 rounded-xl px-2.5 h-8.5 text-xs font-medium text-[#047857] hover:bg-[#ecfdf5] cursor-pointer"
              >
                <RotateCcw className="size-3" /> Reset
              </button>
            )}

            {data?.available && (
              <span className="ml-auto text-[11px] text-[#6e7f78] hidden md:inline">
                Showing <strong className="text-[#0f3d2e]">{data.rules.length}</strong> of{" "}
                <strong className="text-[#0f3d2e]">{data.total_rules_found ?? data.rules.length}</strong> product pairs
              </span>
            )}
          </div>

          {showFilters && (
            <div className="flex flex-wrap items-center gap-6 pt-1 text-[11px] text-[#54655e]">
              <label className="flex items-center gap-2.5">
                <span className="w-24">Min Confidence</span>
                <input
                  type="range"
                  min="0.02"
                  max="0.7"
                  step="0.02"
                  value={minConf}
                  onChange={(e) => setMinConf(Number(e.target.value))}
                  className="w-28 accent-[#0f3d2e] cursor-pointer"
                />
                <span className="font-mono font-semibold text-[#0f3d2e] w-9">{Math.round(minConf * 100)}%</span>
              </label>
              <label className="flex items-center gap-2.5">
                <span className="w-20">Min Support</span>
                <input
                  type="range"
                  min="0.001"
                  max="0.1"
                  step="0.002"
                  value={minSupport}
                  onChange={(e) => setMinSupport(Number(e.target.value))}
                  className="w-28 accent-[#0f3d2e] cursor-pointer"
                />
                <span className="font-mono font-semibold text-[#0f3d2e] w-11">
                  {(minSupport * 100).toFixed(1)}%
                </span>
              </label>
            </div>
          )}
        </div>
      )}

      {/* Body */}
      <div className="p-6 space-y-8">
        {loading ? (
          <div className="space-y-4">
            <Skeleton className="h-24 rounded-2xl" />
            <div className="grid lg:grid-cols-12 gap-6">
              <Skeleton className="lg:col-span-7 h-80 rounded-2xl" />
              <Skeleton className="lg:col-span-5 h-80 rounded-2xl" />
            </div>
          </div>
        ) : !data?.available ? (
          <div className="flex flex-col sm:flex-row items-start sm:items-center gap-4 rounded-2xl border border-dashed border-[#cbd8d2] bg-[#fafcfb] p-6">
            <div className="flex size-12 shrink-0 items-center justify-center rounded-2xl bg-[#f0f6f3] text-[#0f3d2e]">
              <ShoppingBasket className="size-5" />
            </div>
            <div className="space-y-1.5">
              <h3 className="text-sm font-semibold text-[#18221e]">
                Transaction-level basket data needed for product pairing
              </h3>
              <p className="text-xs text-[#5f6f68] leading-relaxed max-w-2xl">
                {data?.reason ||
                  "Upload transaction-level sales records where multiple products share the same Order, Invoice, or Receipt ID."}
              </p>
              {data?.missing_requirements && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {data.missing_requirements.map((m) => (
                    <Badge key={m} variant="amber">
                      {m}
                    </Badge>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          <>
            {/* Unresolved Product Warning (Honest Fallback) */}
            {(data.unresolved_product_count || 0) > 0 && (
              <div className="flex items-start gap-2.5 rounded-2xl border border-amber-200 bg-amber-50/80 px-4 py-3 text-xs text-amber-900">
                <AlertTriangle className="size-4 shrink-0 mt-0.5 text-amber-600" />
                <div>
                  <span className="font-semibold">Some product names could not be matched.</span>{" "}
                  {data.unresolved_product_count} item occurrence(s) had IDs missing from your product catalog and are
                  labeled <em>&ldquo;Unknown product&rdquo;</em> instead of raw codes. Upload or update your Product
                  Master sheet to resolve them.
                </div>
              </div>
            )}

            {/* "What We Discovered" Highlighted AI Business Insight */}
            <div className="rounded-2xl border border-[#a7f3d0] bg-gradient-to-br from-[#ecfdf5] via-white to-[#f4faf7] p-5">
              <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                <div className="flex items-start gap-3">
                  <span className="inline-flex size-9 shrink-0 items-center justify-center rounded-xl bg-[#0f3d2e] text-[#34d399] mt-0.5">
                    <Sparkles className="size-4" />
                  </span>
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-[#047857]">
                        What We Discovered
                      </span>
                      {insight?.ai_status === "ok" && insight.provider ? (
                        <Badge variant="emerald" className="text-[10px]">
                          AI Advisor · {insight.provider.charAt(0).toUpperCase() + insight.provider.slice(1)}
                        </Badge>
                      ) : (
                        <Badge variant="neutral" className="text-[10px]">
                          Statistical Summary
                        </Badge>
                      )}
                    </div>
                    <h3 className="text-base font-semibold text-[#0f3d2e]">
                      {insightLoading && !insight
                        ? "Analyzing your top product combinations..."
                        : insight?.headline ||
                          (data.rules[0]
                            ? `Top Pairing: ${data.rules[0].product_a} + ${data.rules[0].product_b}`
                            : "Product Pairing Insights")}
                    </h3>
                    <p className="text-xs sm:text-[13px] text-[#334155] leading-relaxed max-w-4xl">
                      {insightLoading && !insight
                        ? "Reading calculated support, confidence, and lift values from your transactions..."
                        : insight?.narrative || data.default_narrative}
                    </p>
                    {insight?.tips && insight.tips.length > 0 && (
                      <div className="flex flex-wrap gap-2 pt-1.5">
                        {insight.tips.map((tip, i) => (
                          <span
                            key={i}
                            className="inline-flex items-center gap-1.5 rounded-lg bg-white/90 border border-[#cfe7db] px-2.5 py-1 text-[11px] text-[#065f46]"
                          >
                            <CheckCircle2 className="size-3 text-[#10b981] shrink-0" />
                            <span>{tip}</span>
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  loading={insightLoading}
                  onClick={() => fetchInsight(data.active_sheet_id)}
                  className="shrink-0 self-start"
                >
                  <RefreshCw className="size-3.5" /> Refresh Insight
                </Button>
              </div>
            </div>

            {/* Filtered Empty State */}
            {data.rules.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-[#cbd8d2] bg-[#fafcfb] p-10 text-center space-y-2">
                <p className="text-sm font-semibold text-[#18221e]">
                  No product combinations match your current filters
                </p>
                <p className="text-xs text-[#6e7f78]">
                  Try lowering the Min Lift / Confidence sliders, switching category, or clearing your search query.
                </p>
                {hasCustomFilters && (
                  <Button variant="secondary" size="sm" onClick={resetFilters} className="mt-2">
                    <RotateCcw className="size-3.5" /> Reset All Filters
                  </Button>
                )}
              </div>
            ) : (
              <>
                {/* Main Interactive Network or Table View */}
                {view === "network" ? (
                  <div className="grid xl:grid-cols-12 gap-6 items-stretch">
                    {/* Interactive SVG Relationship Network */}
                    <div className="xl:col-span-7 flex flex-col rounded-2xl border border-[#e5ece8] bg-[#f8fbf9] overflow-hidden relative">
                      {/* Graph Toolbar & Category Legend */}
                      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 border-b border-[#e8efeb] bg-white/80">
                        <div className="flex flex-wrap items-center gap-2">
                          {legendCategories.map((cat) => {
                            const col = getColorForCategory(cat);
                            return (
                              <span
                                key={cat}
                                className="inline-flex items-center gap-1.5 text-[10px] font-medium text-[#475569]"
                              >
                                <span
                                  className="size-2.5 rounded-full shrink-0"
                                  style={{ backgroundColor: col.fill }}
                                />
                                {truncateText(cat, 16)}
                              </span>
                            );
                          })}
                        </div>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            aria-label="Zoom in"
                            onClick={() => setZoom((z) => Math.min(2.0, Number((z + 0.2).toFixed(2))))}
                            className="inline-flex size-7 items-center justify-center rounded-lg border border-[#dce6e0] bg-white text-[#0f3d2e] hover:bg-[#f1f6f3] cursor-pointer"
                          >
                            <ZoomIn className="size-3.5" />
                          </button>
                          <button
                            type="button"
                            aria-label="Zoom out"
                            onClick={() => setZoom((z) => Math.max(0.7, Number((z - 0.2).toFixed(2))))}
                            className="inline-flex size-7 items-center justify-center rounded-lg border border-[#dce6e0] bg-white text-[#0f3d2e] hover:bg-[#f1f6f3] cursor-pointer"
                          >
                            <ZoomOut className="size-3.5" />
                          </button>
                          <button
                            type="button"
                            aria-label="Reset zoom and pan"
                            onClick={() => {
                              setZoom(1);
                              setPan({ x: 0, y: 0 });
                            }}
                            className="inline-flex size-7 items-center justify-center rounded-lg border border-[#dce6e0] bg-white text-[#0f3d2e] hover:bg-[#f1f6f3] cursor-pointer"
                          >
                            <RotateCcw className="size-3.5" />
                          </button>
                        </div>
                      </div>

                      {/* Graph Canvas */}
                      <div className="relative flex-1 min-h-[380px]">
                        <svg
                          viewBox={`0 0 ${svgWidth} ${svgHeight}`}
                          className="w-full h-[390px] sm:h-[420px] select-none cursor-grab active:cursor-grabbing"
                          onPointerDown={handlePointerDown}
                          onPointerMove={handlePointerMove}
                          onPointerUp={handlePointerUp}
                          onPointerLeave={handlePointerUp}
                        >
                          <defs>
                            <pattern id="basketDots" x="0" y="0" width="22" height="22" patternUnits="userSpaceOnUse">
                              <circle cx="2" cy="2" r="1" fill="#dbe6e0" />
                            </pattern>
                          </defs>
                          <rect width={svgWidth} height={svgHeight} fill="url(#basketDots)" />

                          <g transform={`translate(${cx + pan.x}, ${cy + pan.y}) scale(${zoom}) translate(${-cx}, ${-cy})`}>
                            {/* Edges */}
                            {edges.map((e) => {
                              const p1 = nodePositions[e.source];
                              const p2 = nodePositions[e.target];
                              if (!p1 || !p2) return null;
                              const isHovered = hoveredEdge === e.rule_id;
                              const active =
                                (!hoveredNode && !hoveredEdge) ||
                                isHovered ||
                                hoveredNode === e.source ||
                                hoveredNode === e.target;
                              const strokeW = Math.min(6, Math.max(1.4, (e.lift - 0.85) * 1.65));
                              return (
                                <g key={e.rule_id} data-interactive="true">
                                  {/* Invisible hit area for easy edge clicking */}
                                  <line
                                    x1={p1.x}
                                    y1={p1.y}
                                    x2={p2.x}
                                    y2={p2.y}
                                    stroke="transparent"
                                    strokeWidth={14}
                                    className="cursor-pointer"
                                    onMouseEnter={() => setHoveredEdge(e.rule_id)}
                                    onMouseLeave={() => setHoveredEdge(null)}
                                    onClick={() => openDetail(e.source, e.target)}
                                  />
                                  <line
                                    x1={p1.x}
                                    y1={p1.y}
                                    x2={p2.x}
                                    y2={p2.y}
                                    stroke={isHovered ? "#047857" : active ? "#10b981" : "#cfdcd5"}
                                    strokeOpacity={isHovered ? 0.95 : active ? 0.65 : 0.2}
                                    strokeWidth={isHovered ? strokeW + 1.4 : strokeW}
                                    strokeLinecap="round"
                                    className="pointer-events-none transition-all duration-200"
                                  />
                                  <title>
                                    {`${e.source} + ${e.target} | Lift ${e.lift}× | Confidence ${e.confidence_pct}% | ${e.together_count} transactions (click to explore)`}
                                  </title>
                                </g>
                              );
                            })}

                            {/* Nodes with Collision-Free Radial Labels */}
                            {nodes.map((n) => {
                              const pos = nodePositions[n.id];
                              if (!pos) return null;
                              const catColor = getColorForCategory(n.category);
                              const isDirect = hoveredNode === n.id;
                              const active =
                                !hoveredNode ||
                                isDirect ||
                                edges.some(
                                  (e) =>
                                    (e.source === hoveredNode && e.target === n.id) ||
                                    (e.target === hoveredNode && e.source === n.id)
                                );
                              const cosA = Math.cos(pos.angle);
                              const sinA = Math.sin(pos.angle);
                              let textAnchor: "start" | "end" | "middle" = "middle";
                              let lx = 0;
                              let ly = 0;
                              if (cosA > 0.28) {
                                textAnchor = "start";
                                lx = pos.r + 9;
                                ly = 4;
                              } else if (cosA < -0.28) {
                                textAnchor = "end";
                                lx = -(pos.r + 9);
                                ly = 4;
                              } else if (sinA >= 0) {
                                textAnchor = "middle";
                                lx = 0;
                                ly = pos.r + 16;
                              } else {
                                textAnchor = "middle";
                                lx = 0;
                                ly = -(pos.r + 10);
                              }

                              const displayLabel = truncateText(n.full_name, 20);
                              const topPartner = n.related?.[0];

                              return (
                                <g
                                  key={n.id}
                                  data-interactive="true"
                                  transform={`translate(${pos.x}, ${pos.y})`}
                                  className="cursor-pointer"
                                  onMouseEnter={() => setHoveredNode(n.id)}
                                  onMouseLeave={() => setHoveredNode(null)}
                                  onClick={() => {
                                    if (topPartner) openDetail(n.full_name, topPartner);
                                  }}
                                >
                                  <title>
                                    {`${n.full_name} (${n.category || "General"}) · ${n.frequency.toLocaleString()} orders`}
                                  </title>
                                  {isDirect && (
                                    <circle
                                      r={pos.r + 6}
                                      fill={catColor.fill}
                                      fillOpacity={0.14}
                                    />
                                  )}
                                  <circle
                                    r={pos.r}
                                    fill={active ? catColor.fill : "#cbd8d2"}
                                    stroke="white"
                                    strokeWidth={2.5}
                                    className="transition-all duration-200"
                                  />
                                  <text
                                    textAnchor="middle"
                                    dominantBaseline="central"
                                    fontSize={pos.r > 16 ? "9" : "7.5"}
                                    fontWeight={700}
                                    fill="white"
                                    className="pointer-events-none"
                                  >
                                    {getInitials(n.full_name)}
                                  </text>
                                  {/* White halo behind product label for crisp legibility */}
                                  <text
                                    x={lx}
                                    y={ly}
                                    textAnchor={textAnchor}
                                    fontSize="10.5"
                                    fontWeight={isDirect ? 700 : 600}
                                    fill={active ? "#0f172a" : "#94a3b8"}
                                    stroke="white"
                                    strokeWidth={3.5}
                                    paintOrder="stroke"
                                    className="pointer-events-none transition-colors duration-200"
                                  >
                                    {displayLabel}
                                  </text>
                                </g>
                              );
                            })}
                          </g>
                        </svg>

                        {/* Floating Hover Tooltip Card */}
                        {hoveredNodeObj && (
                          <div className="absolute left-3 bottom-3 max-w-[270px] rounded-xl border border-[#dce6e0] bg-white/95 backdrop-blur-sm shadow-lg p-3 text-xs pointer-events-none">
                            <div className="flex items-start justify-between gap-2">
                              <p className="font-semibold text-[#0f3d2e] leading-snug">{hoveredNodeObj.full_name}</p>
                              <span
                                className="shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium"
                                style={{
                                  backgroundColor: getColorForCategory(hoveredNodeObj.category).soft,
                                  color: getColorForCategory(hoveredNodeObj.category).text,
                                }}
                              >
                                {hoveredNodeObj.category || "General"}
                              </span>
                            </div>
                            <p className="text-[11px] text-[#54655e] mt-1">
                              Bought in <strong className="font-mono text-[#0f3d2e]">{hoveredNodeObj.frequency.toLocaleString()}</strong> transactions
                            </p>
                            {hoveredNodeObj.related && hoveredNodeObj.related.length > 0 && (
                              <div className="mt-1.5 pt-1.5 border-t border-[#edf3ef]">
                                <p className="text-[10px] uppercase tracking-wider text-[#7c8e86]">Often paired with</p>
                                <p className="text-[11px] text-[#334155] mt-0.5 leading-snug">
                                  {hoveredNodeObj.related.join(", ")}
                                </p>
                              </div>
                            )}
                          </div>
                        )}
                      </div>

                      {/* Graph Footer Hint */}
                      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-t border-[#e8efeb] bg-white/80 text-[11px] text-[#6e7f78]">
                        <span>Hover a product to highlight links · Click any line or node to explore · Drag to pan</span>
                        <span className="font-mono text-[#0f3d2e]">
                          {data.multi_item_baskets?.toLocaleString()} multi-item baskets
                        </span>
                      </div>
                    </div>

                    {/* Right-Side Business-Friendly Association Rule Cards */}
                    <div className="xl:col-span-5 flex flex-col gap-3 max-h-[505px] overflow-y-auto pr-1">
                      {data.rules.slice(0, 8).map((r) => {
                        const caColor = getColorForCategory(r.category_a);
                        const st = strengthLabel(r.strength);
                        return (
                          <div
                            key={r.id}
                            className="rounded-2xl border border-[#e5ece8] bg-white p-4 hover:border-[#10b981] hover:shadow-sm transition-all"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0">
                                <div className="flex flex-wrap items-center gap-1.5 text-[14px] font-semibold text-[#0f3d2e]">
                                  <span className="truncate max-w-[180px]" title={r.product_a}>
                                    {r.product_a}
                                  </span>
                                  <Plus className="size-3.5 text-[#10b981] shrink-0" />
                                  <span className="truncate max-w-[180px]" title={r.product_b}>
                                    {r.product_b}
                                  </span>
                                </div>
                                <p className="text-[11px] text-[#6e7f78] mt-0.5 flex flex-wrap items-center gap-1.5">
                                  <span>Frequently purchased together</span>
                                  {r.category_a && (
                                    <span
                                      className="rounded-full px-1.5 py-0.5 text-[9.5px] font-medium"
                                      style={{ backgroundColor: caColor.soft, color: caColor.text }}
                                    >
                                      {r.category_a}
                                    </span>
                                  )}
                                </p>
                              </div>
                              <Badge variant={st.variant} className="shrink-0">
                                {st.text}
                              </Badge>
                            </div>

                            <div className="grid grid-cols-4 gap-2 mt-3 rounded-xl bg-[#f7faf8] px-3 py-2 text-center">
                              <div title="How common this combination is across all transactions">
                                <p className="text-[9.5px] uppercase tracking-wider text-[#6e7f78]">Support</p>
                                <p className="text-xs font-bold font-mono text-[#0f3d2e]">{r.support_pct}%</p>
                              </div>
                              <div title="How often buyers of the first product also buy the second">
                                <p className="text-[9.5px] uppercase tracking-wider text-[#6e7f78]">Confidence</p>
                                <p className="text-xs font-bold font-mono text-[#0f3d2e]">{r.confidence_pct}%</p>
                              </div>
                              <div title="Strength compared with random independent buying">
                                <p className="text-[9.5px] uppercase tracking-wider text-[#6e7f78]">Lift</p>
                                <p className="text-xs font-bold font-mono text-[#047857]">{r.lift}×</p>
                              </div>
                              <div title="Number of transactions containing both products">
                                <p className="text-[9.5px] uppercase tracking-wider text-[#6e7f78]">Receipts</p>
                                <p className="text-xs font-bold font-mono text-[#0f3d2e]">{r.together_count.toLocaleString()}</p>
                              </div>
                            </div>

                            <div className="mt-2.5 flex justify-end">
                              <Button variant="ghost" size="sm" onClick={() => openDetail(r.product_a, r.product_b)}>
                                Explore Opportunity <ArrowRight className="size-3.5" />
                              </Button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ) : (
                  <div className="overflow-x-auto rounded-2xl border border-[#e5ece8]">
                    <table className="w-full text-xs">
                      <thead className="bg-[#f7faf8] border-b border-[#e5ece8] text-left text-[10px] uppercase tracking-wider text-[#6e7f78]">
                        <tr>
                          <th className="py-2.5 pl-4 pr-3">Product Combination</th>
                          <th className="py-2.5 px-3">Category</th>
                          <th className="py-2.5 px-3 text-right">Receipts</th>
                          <th className="py-2.5 px-3 text-right">Support</th>
                          <th className="py-2.5 px-3 text-right">Confidence</th>
                          <th className="py-2.5 px-3 text-right">Lift</th>
                          <th className="py-2.5 pl-3 pr-4 text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#f2f6f4]">
                        {data.rules.map((r) => (
                          <tr key={r.id} className="hover:bg-[#f7faf8] transition-colors">
                            <td className="py-2.5 pl-4 pr-3 font-medium text-[#0f3d2e]">
                              <span title={r.product_a}>{r.product_a}</span>
                              <span className="text-[#10b981] mx-1.5 font-bold">+</span>
                              <span title={r.product_b}>{r.product_b}</span>
                            </td>
                            <td className="py-2.5 px-3 text-[#54655e]">
                              {[r.category_a, r.category_b].filter(Boolean).filter((v, i, arr) => arr.indexOf(v) === i).join(" / ") || "—"}
                            </td>
                            <td className="py-2.5 px-3 text-right font-mono">{r.together_count.toLocaleString()}</td>
                            <td className="py-2.5 px-3 text-right font-mono">{r.support_pct}%</td>
                            <td className="py-2.5 px-3 text-right font-mono">{r.confidence_pct}%</td>
                            <td className="py-2.5 px-3 text-right">
                              <Badge variant={r.lift >= 1.5 ? "emerald" : "neutral"}>{r.lift}×</Badge>
                            </td>
                            <td className="py-2.5 pl-3 pr-4 text-right">
                              <Button variant="ghost" size="sm" onClick={() => openDetail(r.product_a, r.product_b)}>
                                Explore
                              </Button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* SMART STORE SUGGESTIONS SECTION */}
                {smartSuggestions.length > 0 && (
                  <div className="pt-6 border-t border-[#edf3ef] space-y-4">
                    <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="inline-flex size-8 items-center justify-center rounded-xl bg-[#ecfdf5] text-[#047857] border border-[#a7f3d0]">
                            <Store className="size-4" />
                          </span>
                          <h3 className="text-base font-semibold tracking-tight text-[#0f3d2e]">
                            Smart Store Suggestions
                          </h3>
                        </div>
                        <p className="text-xs text-[#5f6f68] mt-1">
                          Discover simple ways to improve product placement, cross-selling and customer shopping experience.
                        </p>
                      </div>
                      <Badge variant="neutral" className="self-start sm:self-auto text-[10px]">
                        <Lightbulb className="size-3 text-amber-500" /> Testable merchandising ideas
                      </Badge>
                    </div>

                    <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">
                      {smartSuggestions.map((sug) => {
                        const cA = getColorForCategory(sug.category_a);
                        const cB = getColorForCategory(sug.category_b);
                        return (
                          <article
                            key={sug.id}
                            className="flex flex-col justify-between rounded-2xl border border-[#e3ece7] bg-white p-5 hover:border-[#10b981] hover:shadow-[0_6px_22px_rgba(15,61,46,0.06)] transition-all"
                          >
                            <div className="space-y-3">
                              {/* Dual Category-Colored Product Badges */}
                              <div className="flex items-center justify-between gap-2">
                                <div className="flex items-center -space-x-2">
                                  <span
                                    title={sug.product_a}
                                    className="inline-flex size-10 items-center justify-center rounded-xl text-xs font-bold text-white ring-2 ring-white shadow-sm"
                                    style={{ backgroundColor: cA.fill }}
                                  >
                                    {getInitials(sug.product_a)}
                                  </span>
                                  <span
                                    title={sug.product_b}
                                    className="inline-flex size-10 items-center justify-center rounded-xl text-xs font-bold text-white ring-2 ring-white shadow-sm"
                                    style={{ backgroundColor: cB.fill }}
                                  >
                                    {getInitials(sug.product_b)}
                                  </span>
                                </div>
                                <Badge variant={sug.strength === "strong" ? "emerald" : "forest"}>
                                  {sug.lift}× lift
                                </Badge>
                              </div>

                              <div>
                                <p className="text-[10.5px] font-semibold uppercase tracking-wider text-[#047857]">
                                  {sug.headline}
                                </p>
                                <h4 className="text-[15px] font-semibold text-[#0f3d2e] mt-1 leading-snug">
                                  <span title={sug.product_a}>{truncateText(sug.product_a, 24)}</span>
                                  <span className="text-[#10b981] mx-1.5">+</span>
                                  <span title={sug.product_b}>{truncateText(sug.product_b, 24)}</span>
                                </h4>
                                <p className="text-xs text-[#475569] mt-1.5 leading-relaxed">{sug.explanation}</p>
                              </div>

                              {/* Compact Stats Strip */}
                              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl bg-[#f7faf8] px-3 py-2 text-[11px] text-[#54655e]">
                                <span>
                                  Support <strong className="font-mono text-[#0f3d2e]">{sug.support_pct}%</strong>
                                </span>
                                <span>
                                  Confidence <strong className="font-mono text-[#0f3d2e]">{sug.confidence_pct}%</strong>
                                </span>
                                <span>
                                  <strong className="font-mono text-[#0f3d2e]">{sug.together_count.toLocaleString()}</strong>{" "}
                                  baskets
                                </span>
                              </div>

                              {/* Recommended Action */}
                              <div className="rounded-xl border border-[#e3f2ea] bg-[#f4faf7] p-3 text-xs text-[#065f46]">
                                <span className="font-semibold flex items-center gap-1.5">
                                  <Layers className="size-3.5 text-[#10b981]" /> Suggested Action
                                </span>
                                <p className="mt-1 leading-relaxed text-[#284237]">{sug.recommended_action}</p>
                              </div>
                            </div>

                            <div className="mt-4 pt-3 border-t border-[#f1f5f3] flex justify-end">
                              <Button
                                variant="secondary"
                                size="sm"
                                onClick={() => openDetail(sug.product_a, sug.product_b)}
                                className="w-full"
                              >
                                Explore Opportunity <ArrowRight className="size-3.5" />
                              </Button>
                            </div>
                          </article>
                        );
                      })}
                    </div>
                  </div>
                )}
              </>
            )}

            {/* Provenance & Disclaimer Footer */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pt-2 text-[11px] text-[#7c8e86] border-t border-[#f2f6f4]">
              <p>
                {data.note} Source: <strong className="text-[#4b5d56]">{data.source}</strong>
                {data.label_source ? ` · Labels: ${data.label_source}` : ""}
              </p>
              <p className="font-mono shrink-0">
                {data.total_transactions?.toLocaleString()} transactions
                {data.sampled_recent_25k ? " (latest 25k sampled)" : ""}
              </p>
            </div>
          </>
        )}
      </div>

      {/* Explore Opportunity Modal */}
      <Modal
        open={detailOpen}
        onClose={() => setDetailOpen(false)}
        title={
          detail?.combination
            ? `${detail.combination.product_a} + ${detail.combination.product_b}`
            : "Product Opportunity Details"
        }
        subtitle={detail?.source ? `Based on ${detail.source}` : undefined}
        maxWidth="max-w-2xl"
      >
        {detailLoading ? (
          <Skeleton className="h-52" />
        ) : !detail?.found || !detail.combination ? (
          <p className="text-sm text-[#6e7f78]">{detail?.reason || "Combination details unavailable."}</p>
        ) : (
          <div className="space-y-5 text-sm">
            {/* Dual Product Header Pills */}
            <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-[#e5ece8] bg-[#f8fbf9] p-4">
              {[
                { name: detail.combination.product_a, cat: detail.combination.category_a, cnt: detail.combination.product_a_count },
                { name: detail.combination.product_b, cat: detail.combination.category_b, cnt: detail.combination.product_b_count },
              ].map((item, idx) => {
                const col = getColorForCategory(item.cat);
                return (
                  <React.Fragment key={idx}>
                    {idx === 1 && <Plus className="size-4 text-[#10b981] shrink-0" />}
                    <div className="flex items-center gap-2.5">
                      <span
                        className="inline-flex size-9 items-center justify-center rounded-xl text-xs font-bold text-white"
                        style={{ backgroundColor: col.fill }}
                      >
                        {getInitials(item.name)}
                      </span>
                      <div>
                        <p className="text-xs font-semibold text-[#0f3d2e]">{item.name}</p>
                        <p className="text-[10.5px] text-[#6e7f78]">
                          {item.cat ? `${item.cat} · ` : ""}
                          {item.cnt.toLocaleString()} orders
                        </p>
                      </div>
                    </div>
                  </React.Fragment>
                );
              })}
            </div>

            {/* 4 Key Metrics */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
              {[
                { l: "Support", v: `${detail.combination.support_pct}%`, hint: "Share of all baskets" },
                { l: "Confidence", v: `${detail.combination.confidence_pct}%`, hint: "Follow-on rate" },
                { l: "Lift Score", v: `${detail.combination.lift}×`, hint: "vs random chance" },
                { l: "Together", v: detail.combination.together_count.toLocaleString(), hint: "Shared receipts" },
              ].map((m) => (
                <div key={m.l} className="rounded-xl border border-[#e5ece8] bg-[#f7faf8] p-3">
                  <p className="text-[10px] uppercase tracking-wider text-[#6e7f78]">{m.l}</p>
                  <p className="text-lg font-bold text-[#0f3d2e] font-mono mt-0.5">{m.v}</p>
                  <p className="text-[10px] text-[#7c8e86]">{m.hint}</p>
                </div>
              ))}
            </div>

            <div className="rounded-xl border border-[#a7f3d0] bg-[#ecfdf5]/70 p-4 text-xs text-[#065f46] leading-relaxed">
              {detail.statistical_explanation}
            </div>

            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wider text-[#6e7f78] mb-2">
                Suggested Merchandising Experiments
              </h4>
              <ul className="space-y-1.5 text-xs text-[#334155]">
                {(detail.merchandising_actions || []).map((a, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <CheckCircle2 className="size-3.5 text-[#10b981] shrink-0 mt-0.5" />
                    <span>{a}</span>
                  </li>
                ))}
              </ul>
              <p className="text-[10.5px] text-[#7c8e86] mt-2">
                Treat these as testable store experiments — measure sales lift over 2–4 weeks before scaling.
              </p>
            </div>

            {detail.combination.sample_transactions.length > 0 && (
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-[#6e7f78] mb-1.5">
                  Sample Supporting Receipt References
                </h4>
                <div className="flex flex-wrap gap-1.5">
                  {detail.combination.sample_transactions.map((t) => (
                    <Badge key={t} variant="neutral" className="font-mono text-[10px]">
                      #{t}
                    </Badge>
                  ))}
                </div>
              </div>
            )}

            {detail.related_combinations && detail.related_combinations.length > 0 && (
              <div className="pt-3 border-t border-[#eef3f0]">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-[#6e7f78] mb-2">
                  Related Product Combinations
                </h4>
                <div className="flex flex-wrap gap-2">
                  {detail.related_combinations.map((rc) => (
                    <button
                      key={rc.id}
                      type="button"
                      onClick={() => openDetail(rc.product_a, rc.product_b)}
                      className="rounded-xl border border-[#dce6e0] bg-white px-3 py-1.5 text-[11px] font-medium text-[#0f3d2e] hover:border-[#10b981] hover:bg-[#f4faf7] cursor-pointer transition"
                    >
                      {rc.product_a} + {rc.product_b} ({rc.lift}×)
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>
    </section>
  );
}
