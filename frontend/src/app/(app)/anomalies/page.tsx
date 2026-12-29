"use client";

import React, { useEffect, useState } from "react";
import { Activity, ShieldAlert } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { formatCurrency } from "@/lib/format";
import type { AnomalyItem } from "@/lib/types";
import { Badge, Card, EmptyState, Skeleton } from "@/components/ui";

export default function AnomaliesPage() {
  const { activeBusiness, toast } = useApp();
  const [data, setData] = useState<{
    available: boolean;
    total_anomalies: number;
    high_severity_count: number;
    note: string;
    anomalies: AnomalyItem[];
    sources_checked: string[];
  } | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!activeBusiness) return;
    setLoading(true);
    apiFetch(`/businesses/${activeBusiness.id}/ml/anomalies`)
      .then((res) => setData(res as typeof data))
      .catch((err) => toast(err instanceof Error ? err.message : "Failed to detect anomalies", "error"))
      .finally(() => setLoading(false));
  }, [activeBusiness?.id]);

  const currency = activeBusiness?.currency || "INR";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
          AI Anomaly Detection
        </h1>
        <p className="text-sm text-[#5f6f68] mt-0.5">
          Isolation Forest, IQR fences & Z-score monitoring across revenue, transactions, and expenses
        </p>
      </div>

      {data?.note && (
        <div className="flex items-center gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3 text-xs text-amber-900">
          <ShieldAlert className="size-4 shrink-0" />
          <span>{data.note}</span>
        </div>
      )}

      {loading ? (
        <Skeleton className="h-72" />
      ) : !data?.available ? (
        <EmptyState
          icon={<Activity className="size-5" />}
          title="Insufficient data for anomaly detection"
          description="Upload at least 10 sales, transaction, or expense records."
        />
      ) : data.anomalies.length === 0 ? (
        <EmptyState
          icon={<Activity className="size-5" />}
          title="No significant anomalies detected"
          description="All tracked daily revenue, transaction values, and expense entries fall within expected statistical ranges."
        />
      ) : (
        <>
          <div className="grid grid-cols-3 gap-4">
            <Card className="p-4">
              <p className="text-xs text-[#6e7f78]">Total Flagged</p>
              <p className="text-2xl font-semibold text-[#0f3d2e] mt-1">{data.total_anomalies}</p>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-[#6e7f78]">High Severity</p>
              <p className="text-2xl font-semibold text-red-600 mt-1">{data.high_severity_count}</p>
            </Card>
            <Card className="p-4">
              <p className="text-xs text-[#6e7f78]">Sources Checked</p>
              <p className="text-xs font-medium text-[#18221e] mt-2 truncate">
                {data.sources_checked.join(", ")}
              </p>
            </Card>
          </div>

          <div className="grid gap-3">
            {data.anomalies.map((a) => (
              <Card key={a.id} className="p-5 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Badge variant={a.severity === "high" ? "red" : "amber"}>
                      {a.severity.toUpperCase()}
                    </Badge>
                    <span className="text-sm font-semibold text-[#18221e]">{a.metric}</span>
                    <span className="text-xs text-[#6e7f78]">{a.date}</span>
                  </div>
                  <Badge variant="neutral">{a.method}</Badge>
                </div>

                <div className="flex flex-wrap gap-6 text-xs pt-1">
                  <div>
                    <span className="text-[#6e7f78]">Observed: </span>
                    <strong className="font-mono text-[#0f3d2e]">{formatCurrency(a.observed_value, currency)}</strong>
                  </div>
                  <div>
                    <span className="text-[#6e7f78]">Expected Range: </span>
                    <strong className="font-mono text-[#334155]">{a.expected_range}</strong>
                  </div>
                  <div>
                    <span className="text-[#6e7f78]">Difference from Normal: </span>
                    <strong className={a.deviation_pct >= 0 ? "text-[#047857]" : "text-red-600"}>
                      {a.deviation_pct >= 0 ? "+" : ""}{a.deviation_pct}%
                    </strong>
                  </div>
                </div>

                <p className="text-xs text-[#42524b]">{a.possible_explanation}</p>
                <p className="text-[11px] text-[#6e7f78]">
                  <strong>Suggested check:</strong> {a.suggested_investigation} · Source: {a.source}
                </p>
              </Card>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
