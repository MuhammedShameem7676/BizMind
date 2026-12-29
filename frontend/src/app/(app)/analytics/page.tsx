"use client";

import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowRightLeft, Download } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { downloadCsv, formatCurrency, formatNumber } from "@/lib/format";
import type { DashboardSummary } from "@/lib/types";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";

interface CompareResult {
  metrics: Array<{
    key: string;
    label: string;
    period_a: number | null;
    period_b: number | null;
    delta: number | null;
    pct_change: number | null;
  }>;
}

export default function AnalyticsPage() {
  const { activeBusiness, toast } = useApp();
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [aStart, setAStart] = useState("2026-09-01");
  const [aEnd, setAEnd] = useState("2026-10-15");
  const [bStart, setBStart] = useState("2026-10-16");
  const [bEnd, setBEnd] = useState("2026-12-20");
  const [compare, setCompare] = useState<CompareResult | null>(null);
  const [comparing, setComparing] = useState(false);

  useEffect(() => {
    if (!activeBusiness) return;
    apiFetch<DashboardSummary>(`/businesses/${activeBusiness.id}/analytics/dashboard?granularity=monthly`)
      .then((res) => {
        setSummary(res);
        if (res.provenance.date_range) {
          const s = res.provenance.date_range.start;
          const e = res.provenance.date_range.end;
          const mid = new Date((new Date(s).getTime() + new Date(e).getTime()) / 2);
          const midStr = mid.toISOString().slice(0, 10);
          const nextDay = new Date(mid.getTime() + 86400000).toISOString().slice(0, 10);
          setAStart(s);
          setAEnd(midStr);
          setBStart(nextDay <= e ? nextDay : midStr);
          setBEnd(e);
        }
      })
      .catch(() => {});
  }, [activeBusiness?.id]);

  async function runCompare() {
    if (!activeBusiness) return;
    setComparing(true);
    try {
      const qs = new URLSearchParams({
        period_a_start: aStart,
        period_a_end: aEnd,
        period_b_start: bStart,
        period_b_end: bEnd,
      });
      const res = await apiFetch<CompareResult>(`/businesses/${activeBusiness.id}/analytics/compare?${qs}`);
      setCompare(res);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Comparison failed", "error");
    } finally {
      setComparing(false);
    }
  }

  if (!activeBusiness || !summary?.has_data) {
    return (
      <EmptyState
        title="No analytics available yet"
        description="Upload a dataset in Data & Mapping to compare date periods and inspect product/variant performance."
      />
    );
  }

  const currency = activeBusiness.currency || "INR";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
          Deep Analytics & Period Comparison
        </h1>
        <p className="text-sm text-[#5f6f68] mt-0.5">
          Compare any two custom date windows and inspect item/variant profitability.
        </p>
      </div>

      {/* Period Comparison */}
      <Card className="p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <ArrowRightLeft className="size-4 text-[#0f3d2e]" />
            <h2 className="text-base font-semibold text-[#18221e]">Compare Two Date Periods</h2>
          </div>
          <Button size="sm" loading={comparing} onClick={runCompare}>
            Run Comparison
          </Button>
        </div>

        <div className="grid sm:grid-cols-2 gap-4">
          <div className="rounded-xl bg-[#f7faf8] p-3 border border-[#e8efeb]">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#6e7f78] mb-2">Period A (Baseline)</p>
            <div className="flex items-center gap-2">
              <Input type="date" value={aStart} onChange={(e) => setAStart(e.target.value)} className="h-9 text-xs" />
              <span className="text-xs text-[#6e7f78]">to</span>
              <Input type="date" value={aEnd} onChange={(e) => setAEnd(e.target.value)} className="h-9 text-xs" />
            </div>
          </div>
          <div className="rounded-xl bg-[#f0f9f5] p-3 border border-[#d1fae5]">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-[#047857] mb-2">Period B (Comparison)</p>
            <div className="flex items-center gap-2">
              <Input type="date" value={bStart} onChange={(e) => setBStart(e.target.value)} className="h-9 text-xs" />
              <span className="text-xs text-[#6e7f78]">to</span>
              <Input type="date" value={bEnd} onChange={(e) => setBEnd(e.target.value)} className="h-9 text-xs" />
            </div>
          </div>
        </div>

        {compare && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 pt-2">
            {compare.metrics.map((m) => (
              <div key={m.key} className="rounded-xl border border-[#e5ece8] p-3.5 bg-white">
                <p className="text-[11px] font-medium text-[#6e7f78]">{m.label}</p>
                <p className="text-lg font-semibold text-[#0f3d2e] mt-1">
                  {["transactions", "products_sold"].includes(m.key)
                    ? formatNumber(m.period_b)
                    : formatCurrency(m.period_b, currency)}
                </p>
                <div className="flex items-center justify-between mt-1.5 text-[11px]">
                  <span className="text-[#6e7f78]">
                    vs {["transactions", "products_sold"].includes(m.key)
                      ? formatNumber(m.period_a)
                      : formatCurrency(m.period_a, currency)}
                  </span>
                  {m.pct_change !== null && (
                    <Badge
                      variant={
                        m.key === "expenses"
                          ? m.pct_change <= 0 ? "emerald" : "red"
                          : m.pct_change >= 0 ? "emerald" : "red"
                      }
                    >
                      {m.pct_change >= 0 ? "+" : ""}{m.pct_change}%
                    </Badge>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* Variant Performance (Textile/Apparel dynamic module!) */}
      {summary.variant_performance.length > 0 && (
        <Card className="p-6">
          <h2 className="text-base font-semibold text-[#18221e] mb-1">
            Size & Color Variant Demand
          </h2>
          <p className="text-xs text-[#6e7f78] mb-4">
            Dynamically enabled because Size/Color variant columns were detected in your dataset.
          </p>
          <div className="h-[260px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={summary.variant_performance}>
                <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
                <XAxis dataKey="variant" tick={{ fontSize: 10, fill: "#475569" }} />
                <YAxis tick={{ fontSize: 11, fill: "#64756e" }} tickFormatter={(v) => formatCurrency(v, currency, true)} />
                <Tooltip formatter={(val: unknown) => formatCurrency(Number(val), currency)} />
                <Bar dataKey="revenue" fill="#10b981" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      )}

      {/* Full Top Products Table */}
      <Card className="p-6">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-base font-semibold text-[#18221e]">Full Product / Item Performance</h2>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => downloadCsv(`${activeBusiness.name}_products.csv`, summary.top_products)}
          >
            <Download className="size-3.5" /> Export CSV
          </Button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-[#eef3f0] text-left text-[11px] uppercase tracking-wider text-[#6e7f78]">
              <tr>
                <th className="py-2 pr-3">Product / Item</th>
                <th className="py-2 px-3 text-right">Revenue</th>
                <th className="py-2 px-3 text-right">Gross Profit</th>
                <th className="py-2 px-3 text-right">Margin %</th>
                <th className="py-2 px-3 text-right">Units</th>
                <th className="py-2 pl-3 text-right">Records</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#f2f6f4]">
              {summary.top_products.map((p) => (
                <tr key={p.product} className="hover:bg-[#fafcfb]">
                  <td className="py-2.5 pr-3 font-medium text-[#18221e]">{p.product}</td>
                  <td className="py-2.5 px-3 text-right font-mono text-xs">{formatCurrency(p.revenue, currency)}</td>
                  <td className="py-2.5 px-3 text-right font-mono text-xs">
                    {p.gross_profit !== null && p.gross_profit !== undefined ? formatCurrency(p.gross_profit, currency) : "—"}
                  </td>
                  <td className="py-2.5 px-3 text-right">
                    {p.margin_pct !== null && p.margin_pct !== undefined ? (
                      <Badge variant={p.margin_pct >= 40 ? "emerald" : "neutral"}>{p.margin_pct.toFixed(1)}%</Badge>
                    ) : "—"}
                  </td>
                  <td className="py-2.5 px-3 text-right text-xs">{formatNumber(p.quantity)}</td>
                  <td className="py-2.5 pl-3 text-right text-xs text-[#6e7f78]">{p.records}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
