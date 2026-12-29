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
import { ShieldCheck, Users } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { formatCurrency } from "@/lib/format";
import type { CustomerIntelResponse } from "@/lib/types";
import { Badge, Card, EmptyState, Skeleton } from "@/components/ui";

export default function CustomersPage() {
  const { activeBusiness, toast } = useApp();
  const [data, setData] = useState<CustomerIntelResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!activeBusiness) return;
    setLoading(true);
    apiFetch<CustomerIntelResponse>(`/businesses/${activeBusiness.id}/ml/customers`)
      .then(setData)
      .catch((err) => toast(err instanceof Error ? err.message : "Failed to load customer analytics", "error"))
      .finally(() => setLoading(false));
  }, [activeBusiness?.id]);

  const currency = activeBusiness?.currency || "INR";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
          Customer Insights & Segments
        </h1>
        <p className="text-sm text-[#5f6f68] mt-0.5">
          Groups customers by how recently, how often, and how much they buy so you know who to reward and who to win back
        </p>
      </div>

      {loading ? (
        <Skeleton className="h-80" />
      ) : !data?.available ? (
        <EmptyState
          locked
          icon={<Users className="size-5" />}
          title="Customer Intelligence requires Customer ID"
          description={data?.reason || "Upload a sales dataset containing Customer ID/Reference, Date, and Revenue."}
        />
      ) : (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Card className="p-5">
              <p className="text-xs text-[#6e7f78]">Total Customers</p>
              <p className="text-2xl font-semibold text-[#0f3d2e] mt-1">{data.summary?.total_customers}</p>
              <p className="text-[11px] text-[#6e7f78] mt-1">{data.summary?.repeat_customers} repeat buyers</p>
            </Card>
            <Card className="p-5">
              <p className="text-xs text-[#6e7f78]">Repeat Purchase Rate</p>
              <p className="text-2xl font-semibold text-[#10b981] mt-1">{data.summary?.repeat_rate_pct}%</p>
            </Card>
            <Card className="p-5">
              <p className="text-xs text-[#6e7f78]">At-Risk / Inactive (Recency)</p>
              <p className="text-2xl font-semibold text-amber-600 mt-1">{data.summary?.inactive_at_risk}</p>
              <p className="text-[11px] text-[#6e7f78] mt-1">
                No order in &gt;{data.inactive_threshold_days} days (across all segments)
              </p>
            </Card>
            <Card className="p-5">
              <p className="text-xs text-[#6e7f78]">Est. Yearly Customer Value</p>
              <p className="text-2xl font-semibold text-[#0f3d2e] mt-1">{formatCurrency(data.summary?.avg_estimated_clv, currency)}</p>
              <p className="text-[11px] text-[#6e7f78] mt-1">Projected 12-month spend (CLV)</p>
            </Card>
          </div>

          <div className="grid lg:grid-cols-12 gap-5">
            <Card className="lg:col-span-6 p-6">
              <h2 className="text-base font-semibold text-[#18221e] mb-4">Revenue by Segment</h2>
              <div className="h-[260px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.segments} margin={{ left: 6, right: 6, bottom: 8 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
                    <XAxis
                      dataKey="segment"
                      interval={0}
                      tick={{ fontSize: 10, fill: "#334155" }}
                      tickFormatter={(v: string) => v.replace(" / ", "/").replace("Customers", "Cust.")}
                    />
                    <YAxis tick={{ fontSize: 11, fill: "#64756e" }} tickFormatter={(v) => formatCurrency(v, currency, true)} />
                    <Tooltip formatter={(val: unknown) => formatCurrency(Number(val), currency)} />
                    <Bar dataKey="revenue" fill="#0f3d2e" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="lg:col-span-6 p-6 space-y-3">
              <h2 className="text-base font-semibold text-[#18221e]">Retention Actions by Segment</h2>
              {data.segments.map((s) => (
                <div key={s.segment} className="rounded-xl border border-[#e8efeb] bg-[#fafcfb] p-3.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-[#0f3d2e]">{s.segment}</span>
                    <Badge variant="emerald">{s.customers} ({s.share_pct}%) · {s.revenue_share_pct}% rev</Badge>
                  </div>
                  <p className="text-[#54655e] mt-1">{s.recommended_action}</p>
                </div>
              ))}
            </Card>
          </div>

          <Card className="p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
              <h2 className="text-base font-semibold text-[#18221e]">Top Customers (Privacy-Safe)</h2>
              <div className="flex items-center gap-1.5 text-[11px] text-[#047857]">
                <ShieldCheck className="size-3.5" /> {data.privacy_note}
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="border-b border-[#eef3f0] text-left text-[10px] uppercase tracking-wider text-[#6e7f78]">
                  <tr>
                    <th className="py-2 pr-3">Customer Ref</th>
                    <th className="py-2 px-3">Segment</th>
                    <th className="py-2 px-3 text-right">Orders</th>
                    <th className="py-2 px-3 text-right">Recency (d)</th>
                    <th className="py-2 px-3 text-right">Total Spend</th>
                    <th className="py-2 px-3 text-right">Est. CLV</th>
                    <th className="py-2 pl-3 text-right">Churn Risk</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#f2f6f4]">
                  {data.customers.slice(0, 20).map((c) => (
                    <tr key={c.customer_ref} className="hover:bg-[#fafcfb]">
                      <td className="py-2.5 pr-3 font-mono font-medium text-[#18221e]">{c.customer_ref}</td>
                      <td className="py-2.5 px-3">{c.segment}</td>
                      <td className="py-2.5 px-3 text-right">{c.frequency}</td>
                      <td className="py-2.5 px-3 text-right">{c.recency_days ?? "—"}</td>
                      <td className="py-2.5 px-3 text-right font-mono">{formatCurrency(c.total_spend, currency)}</td>
                      <td className="py-2.5 px-3 text-right font-mono">{formatCurrency(c.estimated_clv, currency)}</td>
                      <td className="py-2.5 pl-3 text-right">
                        <Badge variant={c.churn_risk === "high" ? "red" : c.churn_risk === "medium" ? "amber" : "emerald"}>
                          {c.churn_risk}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
