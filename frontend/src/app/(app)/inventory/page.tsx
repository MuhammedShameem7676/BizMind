"use client";

import React, { useEffect, useState } from "react";
import { Boxes } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { formatCurrency, formatNumber } from "@/lib/format";
import type { InventoryResponse } from "@/lib/types";
import { Badge, Card, EmptyState, Skeleton } from "@/components/ui";

export default function InventoryPage() {
  const { activeBusiness, toast } = useApp();
  const [data, setData] = useState<InventoryResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!activeBusiness) return;
    setLoading(true);
    apiFetch<InventoryResponse>(`/businesses/${activeBusiness.id}/ml/inventory`)
      .then(setData)
      .catch((err) => toast(err instanceof Error ? err.message : "Failed to load inventory", "error"))
      .finally(() => setLoading(false));
  }, [activeBusiness?.id]);

  const currency = activeBusiness?.currency || "INR";
  const ops = data?.operations_summary || {};

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
          {data?.resource_label || "Smart Inventory & Resource Optimization"}
        </h1>
        <p className="text-sm text-[#5f6f68] mt-0.5">
          {data?.methodology || "Safety stock, reorder points, turnover & industry-adapted resource efficiency"}
        </p>
      </div>

      {loading ? (
        <Skeleton className="h-80" />
      ) : !data?.available ? (
        <EmptyState
          locked
          icon={<Boxes className="size-5" />}
          title="No inventory or operational resource data"
          description={data?.reason || "Upload Stock Quantity, Reorder Level, Wastage, Production Output, or Working Hours."}
        />
      ) : (
        <>
          {data.summary && data.items.length > 0 && (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <Card className="p-5">
                <p className="text-xs text-[#6e7f78]">Total Tracked Items</p>
                <p className="text-2xl font-semibold text-[#0f3d2e] mt-1">{data.summary.total_items}</p>
              </Card>
              <Card className="p-5">
                <p className="text-xs text-[#6e7f78]">Stockout Risks</p>
                <p className="text-2xl font-semibold text-red-600 mt-1">{data.summary.stockout_risks}</p>
              </Card>
              <Card className="p-5">
                <p className="text-xs text-[#6e7f78]">Overstock Risks</p>
                <p className="text-2xl font-semibold text-amber-600 mt-1">{data.summary.overstock_risks}</p>
              </Card>
              <Card className="p-5">
                <p className="text-xs text-[#6e7f78]">Est. Reorder Cost</p>
                <p className="text-2xl font-semibold text-[#0f3d2e] mt-1">
                  {formatCurrency(data.summary.total_suggested_order_cost, currency)}
                </p>
              </Card>
            </div>
          )}

          {/* Industry Operations Panel (Manufacturing / Restaurant Wastage) */}
          {(ops.total_production_output || ops.total_wastage || ops.total_working_hours) && (
            <Card className="p-6 space-y-4">
              <h2 className="text-base font-semibold text-[#18221e]">
                Production & Operational Efficiency
              </h2>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                {ops.total_production_output !== undefined && (
                  <div className="rounded-xl bg-[#f7faf8] p-4">
                    <p className="text-xs text-[#6e7f78]">Total Output</p>
                    <p className="text-xl font-semibold text-[#0f3d2e]">{formatNumber(ops.total_production_output)}</p>
                  </div>
                )}
                {ops.total_working_hours !== undefined && (
                  <div className="rounded-xl bg-[#f7faf8] p-4">
                    <p className="text-xs text-[#6e7f78]">Working / Shift Hours</p>
                    <p className="text-xl font-semibold text-[#0f3d2e]">{formatNumber(ops.total_working_hours, 1)}</p>
                  </div>
                )}
                {ops.output_per_hour !== undefined && (
                  <div className="rounded-xl bg-[#ecfdf5] p-4">
                    <p className="text-xs text-[#047857]">Output per Hour</p>
                    <p className="text-xl font-semibold text-[#0f3d2e]">{formatNumber(ops.output_per_hour, 2)}</p>
                  </div>
                )}
                {ops.total_wastage !== undefined && (
                  <div className="rounded-xl bg-amber-50 p-4">
                    <p className="text-xs text-amber-800">Total Wastage / Scrap</p>
                    <p className="text-xl font-semibold text-amber-900">
                      {formatNumber(ops.total_wastage, 1)}
                      {ops.wastage_rate_pct !== undefined && (
                        <span className="text-xs font-medium ml-1.5">({ops.wastage_rate_pct}%)</span>
                      )}
                    </p>
                  </div>
                )}
              </div>
              {ops.top_wastage_items && ops.top_wastage_items.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {ops.top_wastage_items.map((w) => (
                    <Badge key={w.item} variant="amber">
                      {w.item}: {w.wastage}
                    </Badge>
                  ))}
                </div>
              )}
            </Card>
          )}

          {data.items.length > 0 && (
            <Card className="p-6">
              <h2 className="text-base font-semibold text-[#18221e] mb-4">
                Reorder Recommendations & Calculation Transparency
              </h2>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="border-b border-[#eef3f0] text-left text-[10px] uppercase tracking-wider text-[#6e7f78]">
                    <tr>
                      <th className="py-2 pr-3">Item / Material</th>
                      <th className="py-2 px-2 text-right">Stock</th>
                      <th className="py-2 px-2 text-right" title="Reorder Point — restock when your stock drops to this level">Reorder At</th>
                      <th className="py-2 px-2 text-right">Daily Demand</th>
                      <th className="py-2 px-2 text-right">Days Left</th>
                      <th className="py-2 px-2 text-right">Suggest Order</th>
                      <th className="py-2 px-2 text-right">Status</th>
                      <th className="py-2 pl-3">Formula</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#f2f6f4]">
                    {data.items.map((it) => (
                      <tr key={it.item} className="hover:bg-[#fafcfb]">
                        <td className="py-2.5 pr-3">
                          <p className="font-semibold text-[#18221e]">{it.item}</p>
                          {it.supplier && <p className="text-[10px] text-[#6e7f78]">{it.supplier} ({it.lead_time_days}d lead)</p>}
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono">{it.current_stock}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{it.reorder_point}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{it.avg_daily_demand}</td>
                        <td className="py-2.5 px-2 text-right font-mono">
                          {it.days_of_stock_remaining !== null ? `${it.days_of_stock_remaining}d` : "—"}
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono font-semibold text-[#0f3d2e]">
                          {it.suggested_order_qty > 0 ? it.suggested_order_qty : "—"}
                        </td>
                        <td className="py-2.5 px-2 text-right">
                          <Badge variant={it.status === "stockout_risk" ? "red" : it.status === "overstock_risk" ? "amber" : "emerald"}>
                            {it.status.replace("_", " ")}
                          </Badge>
                        </td>
                        <td className="py-2.5 pl-3 text-[10px] text-[#6e7f78] whitespace-nowrap">{it.formula}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
