"use client";

import React, { useEffect, useState } from "react";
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
import { Info, Wallet } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { formatCurrency } from "@/lib/format";
import { Badge, Card, EmptyState, Skeleton } from "@/components/ui";

interface FinanceData {
  available: boolean;
  reason?: string;
  data_quality_warnings?: string[];
  pnl_statement?: {
    revenue: number | null;
    cogs: number | null;
    gross_profit: number | null;
    gross_margin_pct: number | null;
    operating_expenses: number | null;
    employee_costs_detected: number | null;
    fixed_opex_est: number | null;
    variable_opex_est: number | null;
    opex_ratio_pct: number | null;
    net_profit: number | null;
    net_margin_pct: number | null;
    note: string;
  };
  break_even?: {
    available: boolean;
    reason?: string;
    break_even_revenue?: number;
    break_even_orders?: number | null;
    contribution_margin_pct?: number;
    margin_of_safety_pct?: number;
    fixed_only_break_even_revenue?: number | null;
    assumption?: string;
  };
  monthly_pnl?: Array<{
    period: string;
    revenue: number;
    gross_profit?: number | null;
    expenses?: number;
    net_profit?: number;
  }>;
  expense_breakdown?: Array<{ category: string; amount: number; share_pct: number }>;
}

export default function FinancePage() {
  const { activeBusiness, toast } = useApp();
  const [data, setData] = useState<FinanceData | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!activeBusiness) return;
    setLoading(true);
    apiFetch<FinanceData>(`/businesses/${activeBusiness.id}/finance`)
      .then(setData)
      .catch((err) => toast(err instanceof Error ? err.message : "Failed to load financials", "error"))
      .finally(() => setLoading(false));
  }, [activeBusiness?.id]);

  const currency = activeBusiness?.currency || "INR";
  const pnl = data?.pnl_statement;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
          Financial Intelligence & Break-Even
        </h1>
        <p className="text-sm text-[#5f6f68] mt-0.5">
          Strict separation between Revenue, COGS, Gross Profit, Operating Expenses, and Net Profit
        </p>
      </div>

      {loading ? (
        <Skeleton className="h-80" />
      ) : !data?.available || !pnl ? (
        <EmptyState
          icon={<Wallet className="size-5" />}
          title="Financial data not uploaded yet"
          description={data?.reason || "Upload sales and expense datasets to unlock P&L analysis."}
        />
      ) : (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* P&L Waterfall Table */}
            <Card className="lg:col-span-7 p-6">
              <h2 className="text-base font-semibold text-[#18221e] mb-4">Profit & Loss Statement</h2>
              <div className="divide-y divide-[#eef3f0] text-sm">
                {[
                  { label: "Total Revenue (Money In)", val: pnl.revenue, extra: "100.0%", bold: true, color: "text-[#0f3d2e]" },
                  { label: "Less: Direct Product Costs (COGS)", val: pnl.cogs, extra: pnl.cogs !== null && pnl.revenue ? `${((pnl.cogs / pnl.revenue) * 100).toFixed(1)}% of sales` : "—", bold: false, color: "text-[#5f6f68]" },
                  { label: "Gross Profit (After Product Costs)", val: pnl.gross_profit, extra: pnl.gross_margin_pct !== null ? `${pnl.gross_margin_pct}% margin` : "—", bold: true, color: "text-[#047857]" },
                  { label: "Less: Running Costs (Rent, Salaries, Bills)", val: pnl.operating_expenses, extra: pnl.opex_ratio_pct !== null ? `${pnl.opex_ratio_pct}% of sales` : "—", bold: false, color: "text-[#5f6f68]" },
                  { label: "Net Profit (Final Take-Home)", val: pnl.net_profit, extra: pnl.net_margin_pct !== null ? `${pnl.net_margin_pct}% net margin` : "—", bold: true, color: (pnl.net_profit ?? 0) >= 0 ? "text-[#0f3d2e]" : "text-red-600" },
                ].map((row) => (
                  <div key={row.label} className="flex items-center justify-between py-3">
                    <span className={row.bold ? "font-semibold text-[#18221e]" : "text-[#54655e]"}>{row.label}</span>
                    <div className="text-right">
                      <span className={`font-mono ${row.bold ? "text-base font-semibold" : "text-sm"} ${row.color}`}>
                        {row.val !== null ? formatCurrency(row.val, currency) : "N/A"}
                      </span>
                      <span className="block text-[10px] text-[#7c8e86]">{row.extra}</span>
                    </div>
                  </div>
                ))}
              </div>
              <div className="mt-4 flex items-start gap-2 rounded-xl bg-[#f7faf8] p-3 text-[11px] text-[#54655e]">
                <Info className="size-3.5 text-[#0f3d2e] shrink-0 mt-0.5" />
                <span>{pnl.note}</span>
              </div>
            </Card>

            {/* Break-Even Card */}
            <Card className="lg:col-span-5 p-6 flex flex-col justify-between space-y-4">
              <div>
                <h2 className="text-base font-semibold text-[#18221e]">Break-Even Analysis</h2>
                <p className="text-xs text-[#6e7f78] mt-0.5">Minimum revenue required to cover operating costs</p>
              </div>

              {data.break_even?.available ? (
                <div className="space-y-4">
                  <div className="rounded-2xl bg-[#0f3d2e] text-white p-5">
                    <p className="text-xs text-emerald-200">Break-Even Revenue</p>
                    <p className="text-3xl font-semibold mt-1">
                      {formatCurrency(data.break_even.break_even_revenue, currency)}
                    </p>
                    {data.break_even.break_even_orders && (
                      <p className="text-xs text-emerald-100 mt-2">
                        ≈ {data.break_even.break_even_orders.toLocaleString()} orders at current AOV
                      </p>
                    )}
                  </div>
                  <div className="grid grid-cols-2 gap-3 text-xs">
                    <div className="rounded-xl border border-[#e5ece8] p-3">
                      <p className="text-[#6e7f78]">Contribution Margin</p>
                      <p className="text-lg font-semibold text-[#0f3d2e] mt-0.5">
                        {data.break_even.contribution_margin_pct}%
                      </p>
                    </div>
                    <div className="rounded-xl border border-[#e5ece8] p-3">
                      <p className="text-[#6e7f78]">Safety Buffer</p>
                      <p className={`text-lg font-semibold mt-0.5 ${(data.break_even.margin_of_safety_pct ?? 0) >= 0 ? "text-[#10b981]" : "text-red-600"}`}>
                        {data.break_even.margin_of_safety_pct}%
                      </p>
                      <p className="text-[10px] text-[#7c8e86]">Sales cushion vs break-even</p>
                    </div>
                  </div>
                  <p className="text-[11px] text-[#6e7f78]">{data.break_even.assumption}</p>
                  {data.break_even.fixed_only_break_even_revenue !== null && data.break_even.fixed_only_break_even_revenue !== undefined && (
                    <p className="text-[11px] text-[#0f3d2e] font-medium">
                      Break-even sales (fixed costs only): {formatCurrency(data.break_even.fixed_only_break_even_revenue, currency)}
                    </p>
                  )}
                </div>
              ) : (
                <div className="rounded-xl border border-dashed border-[#cbd8d2] p-6 text-center text-xs text-[#6e7f78]">
                  {data.break_even?.reason || "Requires Revenue, COGS, and Operating Expenses."}
                </div>
              )}

              {(pnl.fixed_opex_est !== null || pnl.variable_opex_est !== null) && (
                <div className="flex flex-wrap gap-2 pt-2 border-t border-[#eef3f0]">
                  <Badge variant="neutral">Fixed OpEx est: {formatCurrency(pnl.fixed_opex_est, currency)}</Badge>
                  <Badge variant="neutral">Variable OpEx est: {formatCurrency(pnl.variable_opex_est, currency)}</Badge>
                  {pnl.employee_costs_detected !== null && (
                    <Badge variant="forest">Payroll detected: {formatCurrency(pnl.employee_costs_detected, currency)}</Badge>
                  )}
                </div>
              )}
            </Card>
          </div>

          {/* Monthly P&L Chart */}
          {data.monthly_pnl && data.monthly_pnl.length > 0 && (
            <Card className="p-6">
              <h2 className="text-base font-semibold text-[#18221e] mb-4">Monthly Revenue, Expenses & Profit</h2>
              <div className="h-[300px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.monthly_pnl}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
                    <XAxis dataKey="period" tick={{ fontSize: 11, fill: "#64756e" }} />
                    <YAxis tick={{ fontSize: 11, fill: "#64756e" }} tickFormatter={(v) => formatCurrency(v, currency, true)} />
                    <Tooltip formatter={(val: unknown) => formatCurrency(Number(val), currency)} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <Bar dataKey="revenue" name="Revenue" fill="#0f3d2e" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="expenses" name="OpEx" fill="#f59e0b" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="net_profit" name="Net Profit" fill="#10b981" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
