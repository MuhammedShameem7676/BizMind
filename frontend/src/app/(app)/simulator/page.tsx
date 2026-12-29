"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { RotateCcw, Save, Sliders, Trash2 } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { formatCurrency } from "@/lib/format";
import { Badge, Button, Card, EmptyState, Input } from "@/components/ui";

interface SimResult {
  available: boolean;
  reason?: string;
  disclaimer?: string;
  baseline: { revenue: number; expenses: number; net_profit: number; profit_margin_pct: number };
  projected: { revenue: number; expenses: number; net_profit: number; profit_margin_pct: number };
  deltas: {
    revenue_delta: number;
    revenue_delta_pct: number;
    expense_delta: number;
    profit_delta: number;
    profit_delta_pct: number;
    margin_delta_pts: number;
  };
  inventory_impact_note?: string | null;
}

interface SavedScenario {
  id: string;
  name: string;
  assumptions_json: Record<string, number>;
  baseline_json: { net_profit: number; revenue: number; profit_margin_pct: number };
  projected_json: { net_profit: number; revenue: number; profit_margin_pct: number };
  created_at: string;
}

function SimulatorContent() {
  const { activeBusiness, toast } = useApp();
  const searchParams = useSearchParams();
  const initPrice = Number(searchParams.get("price") || 0) || 0;
  const initExpense = searchParams.get("expense") !== null ? Number(searchParams.get("expense")) : -10;
  const [name, setName] = useState(
    initPrice > 0 ? `Price Optimization (+${initPrice}%)` : "Growth & Efficiency Plan"
  );
  const [assumptions, setAssumptions] = useState({
    price_change_pct: initPrice,
    cost_change_pct: 0,
    volume_change_pct: 0,
    expense_change_pct: initPrice > 0 && searchParams.get("expense") === null ? 0 : initExpense,
    employee_cost_change_pct: 0,
    inventory_change_pct: 0,
  });
  const [result, setResult] = useState<SimResult | null>(null);
  const [saved, setSaved] = useState<SavedScenario[]>([]);
  const [running, setRunning] = useState(false);

  async function loadScenarios() {
    if (!activeBusiness) return;
    const rows = await apiFetch<SavedScenario[]>(`/businesses/${activeBusiness.id}/finance/scenarios`).catch(() => []);
    setSaved(rows);
  }

  async function runSim(save = false) {
    if (!activeBusiness) return;
    setRunning(true);
    try {
      const res = await apiFetch<SimResult>(`/businesses/${activeBusiness.id}/finance/simulate`, {
        method: "POST",
        body: JSON.stringify({ name, ...assumptions, save }),
      });
      setResult(res);
      if (save) {
        toast("Scenario saved for comparison!", "success");
        await loadScenarios();
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Simulation failed", "error");
    } finally {
      setRunning(false);
    }
  }

  useEffect(() => {
    if (!activeBusiness) return;
    runSim(false);
    loadScenarios();
  }, [activeBusiness?.id]);

  async function deleteScenario(id: string) {
    if (!activeBusiness) return;
    await apiFetch(`/businesses/${activeBusiness.id}/finance/scenarios/${id}`, { method: "DELETE" });
    toast("Scenario deleted", "info");
    loadScenarios();
  }

  const currency = activeBusiness?.currency || "INR";

  const sliders: Array<{ key: keyof typeof assumptions; label: string; min: number; max: number }> = [
    { key: "price_change_pct", label: "Selling Price Change (%)", min: -30, max: 40 },
    { key: "cost_change_pct", label: "Purchase Cost / COGS (%)", min: -30, max: 40 },
    { key: "volume_change_pct", label: "Sales Volume (%)", min: -40, max: 60 },
    { key: "expense_change_pct", label: "Operating Expenses (%)", min: -50, max: 50 },
    { key: "employee_cost_change_pct", label: "Employee / Payroll Costs (%)", min: -30, max: 40 },
    { key: "inventory_change_pct", label: "Inventory Buffer Level (%)", min: -40, max: 60 },
  ];

  const compareChart = result?.available
    ? [
        { metric: "Revenue", Historical: result.baseline.revenue, Projected: result.projected.revenue },
        { metric: "Expenses", Historical: result.baseline.expenses, Projected: result.projected.expenses },
        { metric: "Net Profit", Historical: result.baseline.net_profit, Projected: result.projected.net_profit },
      ]
    : [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
          What-If Business Simulator
        </h1>
        <p className="text-sm text-[#5f6f68] mt-0.5">
          Test pricing, volume, and cost scenarios anchored to your historical business actuals
        </p>
      </div>

      {result && !result.available ? (
        <EmptyState
          icon={<Sliders className="size-5" />}
          title="Upload financial data first"
          description={result.reason || "Revenue or expense data is required for scenario modeling."}
        />
      ) : (
        <div className="grid lg:grid-cols-12 gap-5 items-start">
          {/* Controls */}
          <Card className="lg:col-span-5 p-6 space-y-5">
            <div>
              <label className="block text-xs font-medium text-[#42524b] mb-1">Scenario Name</label>
              <Input value={name} onChange={(e) => setName(e.target.value)} />
            </div>

            <div className="space-y-4">
              {sliders.map((s) => (
                <div key={s.key}>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="font-medium text-[#334155]">{s.label}</span>
                    <Badge variant={assumptions[s.key] === 0 ? "neutral" : "forest"}>
                      {assumptions[s.key] > 0 ? "+" : ""}{assumptions[s.key]}%
                    </Badge>
                  </div>
                  <input
                    type="range"
                    min={s.min}
                    max={s.max}
                    step={1}
                    value={assumptions[s.key]}
                    onChange={(e) =>
                      setAssumptions((prev) => ({ ...prev, [s.key]: Number(e.target.value) }))
                    }
                    className="w-full accent-[#0f3d2e] cursor-pointer"
                  />
                </div>
              ))}
            </div>

            <div className="flex flex-wrap gap-2 pt-2">
              <Button loading={running} onClick={() => runSim(false)} className="flex-1">
                Recalculate
              </Button>
              <Button variant="emerald" loading={running} onClick={() => runSim(true)}>
                <Save className="size-4" /> Save
              </Button>
              <Button
                variant="secondary"
                onClick={() =>
                  setAssumptions({
                    price_change_pct: 0,
                    cost_change_pct: 0,
                    volume_change_pct: 0,
                    expense_change_pct: 0,
                    employee_cost_change_pct: 0,
                    inventory_change_pct: 0,
                  })
                }
              >
                <RotateCcw className="size-4" />
              </Button>
            </div>
          </Card>

          {/* Before / After Output */}
          <div className="lg:col-span-7 space-y-5">
            {result?.available && (
              <>
                <div className="grid grid-cols-3 gap-4">
                  <Card className="p-4">
                    <p className="text-[11px] text-[#6e7f78]">Projected Revenue</p>
                    <p className="text-xl font-semibold text-[#0f3d2e] mt-1">
                      {formatCurrency(result.projected.revenue, currency)}
                    </p>
                    <Badge variant={result.deltas.revenue_delta >= 0 ? "emerald" : "red"} className="mt-1.5">
                      {result.deltas.revenue_delta >= 0 ? "+" : ""}{result.deltas.revenue_delta_pct}%
                    </Badge>
                  </Card>
                  <Card className="p-4">
                    <p className="text-[11px] text-[#6e7f78]">Projected Net Profit</p>
                    <p className="text-xl font-semibold text-[#0f3d2e] mt-1">
                      {formatCurrency(result.projected.net_profit, currency)}
                    </p>
                    <Badge variant={result.deltas.profit_delta >= 0 ? "emerald" : "red"} className="mt-1.5">
                      {result.deltas.profit_delta >= 0 ? "+" : ""}{formatCurrency(result.deltas.profit_delta, currency)}
                    </Badge>
                  </Card>
                  <Card className="p-4">
                    <p className="text-[11px] text-[#6e7f78]">Projected Margin</p>
                    <p className="text-xl font-semibold text-[#0f3d2e] mt-1">
                      {result.projected.profit_margin_pct}%
                    </p>
                    <p className="text-[11px] text-[#6e7f78] mt-1.5">
                      vs {result.baseline.profit_margin_pct}% actual ({result.deltas.margin_delta_pts >= 0 ? "+" : ""}{result.deltas.margin_delta_pts} pts)
                    </p>
                  </Card>
                </div>

                <Card className="p-6">
                  <div className="flex items-center justify-between mb-4">
                    <h2 className="text-base font-semibold text-[#18221e]">
                      Historical Actuals vs Scenario Projection
                    </h2>
                    <Badge variant="amber">Assumption Model</Badge>
                  </div>
                  <div className="h-[260px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={compareChart} margin={{ left: 14, right: 8 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
                        <XAxis dataKey="metric" tick={{ fontSize: 12, fill: "#334155" }} />
                        <YAxis tick={{ fontSize: 11, fill: "#64756e" }} tickFormatter={(v) => formatCurrency(v, currency, true)} />
                        <Tooltip formatter={(val: unknown) => formatCurrency(Number(val), currency)} />
                        <Legend wrapperStyle={{ fontSize: 12 }} />
                        <Bar dataKey="Historical" fill="#94a3b8" radius={[6, 6, 0, 0]} />
                        <Bar dataKey="Projected" fill="#10b981" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <p className="text-[11px] text-[#7c8e86] mt-3">{result.disclaimer}</p>
                  {result.inventory_impact_note && (
                    <p className="text-[11px] text-amber-800 mt-1">{result.inventory_impact_note}</p>
                  )}
                </Card>
              </>
            )}

            {/* Saved Scenarios */}
            {saved.length > 0 && (
              <Card className="p-5">
                <h3 className="text-sm font-semibold text-[#18221e] mb-3">Saved Scenarios</h3>
                <div className="space-y-2">
                  {saved.map((sc) => (
                    <div key={sc.id} className="flex items-center justify-between rounded-xl border border-[#e8efeb] bg-[#fafcfb] px-4 py-2.5 text-xs">
                      <div>
                        <p className="font-semibold text-[#18221e]">{sc.name}</p>
                        <p className="text-[#6e7f78]">
                          Projected Profit: <strong className="text-[#0f3d2e]">{formatCurrency(sc.projected_json.net_profit, currency)}</strong>{" "}
                          ({sc.projected_json.profit_margin_pct}% margin) vs {formatCurrency(sc.baseline_json.net_profit, currency)}
                        </p>
                      </div>
                      <button onClick={() => deleteScenario(sc.id)} className="text-[#94a3b8] hover:text-red-600 cursor-pointer">
                        <Trash2 className="size-4" />
                      </button>
                    </div>
                  ))}
                </div>
              </Card>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default function SimulatorPage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-[#5f6f68]">Loading simulator...</div>}>
      <SimulatorContent />
    </Suspense>
  );
}
