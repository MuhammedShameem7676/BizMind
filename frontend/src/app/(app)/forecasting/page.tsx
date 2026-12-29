"use client";

import React, { useEffect, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertCircle, TrendingUp } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { formatCurrency, formatNumber } from "@/lib/format";
import type { ForecastResponse } from "@/lib/types";
import { Badge, Card, EmptyState, Select, Skeleton } from "@/components/ui";

export default function ForecastingPage() {
  const { activeBusiness, toast } = useApp();
  const [metric, setMetric] = useState<"revenue" | "quantity" | "production">("revenue");
  const [horizon, setHorizon] = useState<number>(30);
  const [data, setData] = useState<ForecastResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!activeBusiness) return;
    setLoading(true);
    apiFetch<ForecastResponse>(
      `/businesses/${activeBusiness.id}/ml/forecast?target_metric=${metric}&horizon_days=${horizon}`
    )
      .then(setData)
      .catch((err) => toast(err instanceof Error ? err.message : "Forecast error", "error"))
      .finally(() => setLoading(false));
  }, [activeBusiness?.id, metric, horizon]);

  const currency = activeBusiness?.currency || "INR";
  const fmt = (v: number | null | undefined) =>
    metric === "revenue" ? formatCurrency(v, currency) : formatNumber(v, 0);

  const chartData = [
    ...(data?.history || []).map((h) => ({
      date: h.date,
      actual: h.actual,
      predicted: null as number | null,
      range: null as [number, number] | null,
    })),
    ...(data?.forecast || []).map((f) => ({
      date: f.date,
      actual: null as number | null,
      predicted: f.predicted,
      range: [f.lower, f.upper] as [number, number],
    })),
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
            Machine Learning Forecasting
          </h1>
          <p className="text-sm text-[#5f6f68] mt-0.5">
            Chronological train/test split · Zero leakage · Automatic model selection by hold-out RMSE & WAPE
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Select aria-label="Metric to forecast" value={metric} onChange={(e) => setMetric(e.target.value as "revenue" | "quantity" | "production")} className="h-9 text-xs">
            <option value="revenue">Revenue</option>
            <option value="quantity">Sales Volume (Units)</option>
            <option value="production">Production Output</option>
          </Select>
          <Select aria-label="Forecast duration" value={String(horizon)} onChange={(e) => setHorizon(Number(e.target.value))} className="h-9 text-xs">
            <option value="7">7 Days</option>
            <option value="30">30 Days</option>
            <option value="60">60 Days</option>
            <option value="90">90 Days</option>
          </Select>
        </div>
      </div>

      {loading ? (
        <Skeleton className="h-[420px]" />
      ) : !data?.available ? (
        <EmptyState
          locked
          title="Forecasting unavailable for this metric"
          description={data?.reason || "Upload time-series records with at least 10 distinct dates."}
        />
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Card className="p-5">
              <p className="text-xs text-[#6e7f78]">Projected {data.horizon_days}-Day Total</p>
              <p className="text-2xl font-semibold text-[#0f3d2e] mt-1">{fmt(data.projected_total)}</p>
              {data.growth_vs_recent_pct !== null && data.growth_vs_recent_pct !== undefined && (
                <Badge variant={data.growth_vs_recent_pct >= 0 ? "emerald" : "red"} className="mt-2">
                  {data.growth_vs_recent_pct >= 0 ? "+" : ""}{data.growth_vs_recent_pct}% vs recent window
                </Badge>
              )}
            </Card>
            <Card className="p-5">
              <p className="text-xs text-[#6e7f78]">Winning Model</p>
              <p className="text-sm font-semibold text-[#18221e] mt-1.5">{data.selected_model?.name}</p>
              <p className="text-[11px] text-[#6e7f78] mt-1">Lowest hold-out RMSE</p>
            </Card>
            <Card className="p-5">
              <p className="text-xs text-[#6e7f78]">Typical Forecast Error (WAPE)</p>
              <p className="text-2xl font-semibold text-[#0f3d2e] mt-1">
                {data.selected_model?.wape_pct !== null && data.selected_model?.wape_pct !== undefined
                  ? `${data.selected_model.wape_pct}%`
                  : "—"}
              </p>
              <p className="text-[11px] text-[#6e7f78] mt-1">
                Lower is better · Avg gap: {fmt(data.selected_model?.mae)}
              </p>
            </Card>
            <Card className="p-5">
              <p className="text-xs text-[#6e7f78]">Data Sufficiency</p>
              <div className="mt-2">
                <Badge variant={data.data_sufficiency === "high" ? "emerald" : data.data_sufficiency === "moderate" ? "amber" : "red"}>
                  {data.data_sufficiency?.toUpperCase()}
                </Badge>
              </div>
              <p className="text-[11px] text-[#6e7f78] mt-2">
                {data.train_days} train days / {data.test_days} hold-out test days
              </p>
            </Card>
          </div>

          <Card className="p-6">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h2 className="text-base font-semibold text-[#18221e]">
                  Historical Actuals vs {data.horizon_days}-Day Forecast & 80% Interval
                </h2>
                <p className="text-xs text-[#6e7f78]">Source: {data.source}</p>
              </div>
              <div className="flex items-center gap-4 text-[11px] text-[#5f6f68]">
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-[#0f3d2e]" /> Actual</span>
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-[#10b981]" /> Forecast</span>
                <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-[#a7f3d0]" /> 80% Band</span>
              </div>
            </div>
            <div className="h-[340px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
                  <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#64756e" }} minTickGap={24} />
                  <YAxis tick={{ fontSize: 11, fill: "#64756e" }} tickFormatter={(v) => metric === "revenue" ? formatCurrency(v, currency, true) : formatNumber(v)} />
                  <Tooltip
                    formatter={(val: unknown, name: unknown) => {
                      if (Array.isArray(val)) return [`${fmt(Number(val[0]))} – ${fmt(Number(val[1]))}`, "80% Interval"];
                      return [fmt(Number(val)), name === "actual" ? "Actual" : "Forecast"];
                    }}
                    contentStyle={{ borderRadius: 12, border: "1px solid #e5ece8", fontSize: 12 }}
                  />
                  <Area type="monotone" dataKey="range" fill="#10b981" fillOpacity={0.14} stroke="none" />
                  <Line type="monotone" dataKey="actual" stroke="#0f3d2e" strokeWidth={2} dot={false} connectNulls={false} />
                  <Line type="monotone" dataKey="predicted" stroke="#10b981" strokeWidth={2.4} strokeDasharray="5 4" dot={false} connectNulls={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </Card>

          {/* Model Comparison & Limitations */}
          <div className="grid lg:grid-cols-12 gap-5">
            <Card className="lg:col-span-7 p-6">
              <h3 className="text-sm font-semibold text-[#18221e] mb-3 flex items-center gap-2">
                <TrendingUp className="size-4 text-[#0f3d2e]" /> Candidate Model Leaderboard
              </h3>
              <table className="w-full text-xs">
                <thead className="border-b border-[#eef3f0] text-left text-[10px] uppercase tracking-wider text-[#6e7f78]">
                  <tr>
                    <th className="py-2">Model</th>
                    <th className="py-2 text-right">MAE</th>
                    <th className="py-2 text-right">RMSE</th>
                    <th className="py-2 text-right">WAPE</th>
                    <th className="py-2 text-right">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#f2f6f4]">
                  {data.models_evaluated.map((m) => {
                    const isBest = m.model_id === data.selected_model?.model_id;
                    return (
                      <tr key={m.model_id} className={isBest ? "bg-[#ecfdf5]/60" : ""}>
                        <td className="py-2.5 font-medium text-[#18221e]">{m.name}</td>
                        <td className="py-2.5 text-right font-mono">{m.mae !== null ? fmt(m.mae) : "—"}</td>
                        <td className="py-2.5 text-right font-mono">{m.rmse !== null ? fmt(m.rmse) : "—"}</td>
                        <td className="py-2.5 text-right font-mono">{m.wape_pct !== null ? `${m.wape_pct}%` : "—"}</td>
                        <td className="py-2.5 text-right">
                          {isBest ? (
                            <Badge variant="emerald">Selected</Badge>
                          ) : m.status === "evaluated" ? (
                            <Badge variant="neutral">Evaluated</Badge>
                          ) : (
                            <Badge variant="amber">Skipped</Badge>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Card>

            <Card className="lg:col-span-5 p-6 bg-[#fafcfb] space-y-3">
              <h3 className="text-sm font-semibold text-[#18221e] flex items-center gap-2">
                <AlertCircle className="size-4 text-amber-600" /> Methodology & Limitations
              </h3>
              {data.methodology && (
                <div className="rounded-xl border border-[#e5ece8] bg-white p-3 text-[11px] space-y-1 text-[#42524b]">
                  <p><strong>Split:</strong> {data.methodology.train_range} → test {data.methodology.test_range}</p>
                  <p><strong>Selection:</strong> {data.methodology.selection_criterion}</p>
                  <p><strong>Metrics:</strong> {data.methodology.error_metrics}</p>
                  <p><strong>Intervals:</strong> {data.methodology.interval_basis} (σ={data.methodology.interval_sigma})</p>
                  <p><strong>Calendar Gaps Imputed as 0:</strong> {data.imputed_zero_days ?? 0} day(s)</p>
                </div>
              )}
              <ul className="space-y-2 text-xs text-[#54655e] list-disc pl-4 leading-relaxed">
                {(data.limitations || []).map((lim, i) => (
                  <li key={i}>{lim}</li>
                ))}
              </ul>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
