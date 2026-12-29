"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowUpRight, Lightbulb, RefreshCw, Sparkles } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import type { InsightItem } from "@/lib/types";
import { Badge, Button, Card, EmptyState, Modal, Skeleton } from "@/components/ui";

interface InsightsResponse {
  has_data: boolean;
  insights: InsightItem[];
  period?: string;
  ai_mode?: string;
  ai_status?: string;
  provider?: string | null;
  model?: string | null;
  executive_summary?: string | null;
  ai_error?: string | null;
  cached?: boolean;
}

export default function InsightsPage() {
  const { activeBusiness, toast } = useApp();
  const [resData, setResData] = useState<InsightsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [priorityFilter, setPriorityFilter] = useState<string>("all");

  const [evOpen, setEvOpen] = useState(false);
  const [evTitle, setEvTitle] = useState("");
  const [evData, setEvData] = useState<{ columns: string[]; rows: Record<string, unknown>[]; total_matched: number; source: string | null } | null>(null);

  async function loadInsights(forceRefresh = false) {
    if (!activeBusiness) return;
    setLoading(true);
    try {
      const qs = forceRefresh ? "?force_refresh=true" : "";
      const res = await apiFetch<InsightsResponse>(
        `/businesses/${activeBusiness.id}/insights${qs}`
      );
      setResData(res);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load insights", "error");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadInsights(false);
  }, [activeBusiness?.id]);

  async function viewEvidence(item: InsightItem) {
    if (!activeBusiness || !item.drill_down) return;
    setEvTitle(item.title);
    setEvOpen(true);
    try {
      const qs = new URLSearchParams({
        filter_type: item.drill_down.filter_type,
        filter_value: item.drill_down.filter_value,
        limit: "50",
      });
      const res = await apiFetch<{ columns: string[]; rows: Record<string, unknown>[]; total_matched: number; source: string | null }>(
        `/businesses/${activeBusiness.id}/analytics/drilldown?${qs}`
      );
      setEvData(res);
    } catch {
      toast("Failed to load supporting records", "error");
    }
  }

  const insights = resData?.insights || [];
  const filtered = insights.filter((i) => priorityFilter === "all" || i.priority === priorityFilter);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
              AI Business Insights
            </h1>
            {resData?.ai_status === "ok" && (
              <Badge variant="emerald">
                <Sparkles className="size-3" /> {resData.provider?.toUpperCase()} · {resData.model}
              </Badge>
            )}
            {resData?.ai_status === "unconfigured" && (
              <Link href="/settings">
                <Badge variant="amber" className="cursor-pointer">API Key Not Configured (Statistical Findings)</Badge>
              </Link>
            )}
            {resData?.ai_status === "error" && (
              <Badge variant="red">AI Call Failed (Statistical Findings)</Badge>
            )}
          </div>
          <p className="text-sm text-[#5f6f68] mt-0.5">
            {resData?.ai_status === "ok"
              ? `Real LLM synthesis grounded strictly in calculated Python metrics${resData.period ? ` (${resData.period})` : ""}.`
              : `Verified calculations from your uploaded datasets${resData?.period ? ` (${resData.period})` : ""}.`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {(["all", "high", "medium", "low"] as const).map((p) => (
            <button
              key={p}
              onClick={() => setPriorityFilter(p)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium capitalize transition cursor-pointer ${
                priorityFilter === p
                  ? "bg-[#0f3d2e] text-white"
                  : "bg-white border border-[#dce6e0] text-[#42524b] hover:bg-[#f4f8f6]"
              }`}
            >
              {p}
            </button>
          ))}
          <Button variant="secondary" size="sm" onClick={() => loadInsights(true)} loading={loading}>
            <RefreshCw className="size-3.5" /> Re-analyze
          </Button>
        </div>
      </div>

      {/* Honest AI status banner when unconfigured or error */}
      {resData?.ai_error && (
        <div className={`flex items-start gap-2.5 rounded-xl border px-4 py-3 text-xs ${
          resData.ai_status === "error"
            ? "border-red-200 bg-red-50 text-red-800"
            : "border-amber-200 bg-amber-50 text-amber-900"
        }`}>
          <AlertTriangle className="size-4 shrink-0 mt-0.5" />
          <span>{resData.ai_error}</span>
        </div>
      )}

      {/* Executive Summary from real LLM */}
      {resData?.executive_summary && (
        <Card className="p-5 border-[#a7f3d0] bg-[#ecfdf5]/50">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#047857] mb-1">
            <Sparkles className="size-3.5" />
            Executive AI Summary ({resData.provider} · {resData.model})
            {resData.cached && <span className="text-[10px] font-normal text-[#5f6f68]">(cached)</span>}
          </div>
          <p className="text-sm text-[#18221e] leading-relaxed">{resData.executive_summary}</p>
        </Card>
      )}

      {loading ? (
        <div className="grid gap-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-36" />)}</div>
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={<Lightbulb className="size-5" />}
          title="No insights match this view"
          description="Upload business datasets to automatically detect revenue trends, margin gaps, inventory risks, and anomalies."
        />
      ) : (
        <div className="grid gap-4">
          {filtered.map((item) => (
            <Card key={item.id} className="p-6 space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      variant={
                        item.priority === "high"
                          ? "red"
                          : item.priority === "medium"
                          ? "amber"
                          : "neutral"
                      }
                    >
                      {item.priority.toUpperCase()} PRIORITY
                    </Badge>
                    <Badge variant="forest">{item.category}</Badge>
                    <span className="text-[11px] text-[#6e7f78]">{item.time_period}</span>
                  </div>
                  <h2 className="text-base font-semibold text-[#18221e] pt-1">{item.title}</h2>
                </div>
                {item.drill_down && (
                  <Button variant="secondary" size="sm" onClick={() => viewEvidence(item)}>
                    View Records <ArrowUpRight className="size-3.5" />
                  </Button>
                )}
              </div>

              <p className="text-sm text-[#42524b] leading-relaxed">{item.explanation}</p>

              <div className="flex flex-wrap gap-2">
                {item.evidence.map((ev, idx) => (
                  <div key={idx} className="rounded-xl border border-[#e5ece8] bg-[#f7faf8] px-3 py-1.5">
                    <span className="text-[10px] uppercase tracking-wider text-[#6e7f78] block">{ev.label}</span>
                    <span className="text-xs font-semibold font-mono text-[#0f3d2e]">{ev.value}</span>
                  </div>
                ))}
              </div>

              <div className="grid sm:grid-cols-2 gap-3 pt-2 border-t border-[#eef3f0] text-xs">
                <div>
                  <span className="font-semibold text-[#18221e]">Business Impact: </span>
                  <span className="text-[#54655e]">{item.business_impact}</span>
                </div>
                <div>
                  <span className="font-semibold text-[#0f3d2e]">Recommended Action: </span>
                  <span className="text-[#334155]">{item.recommended_action}</span>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#7c8e86]">
                <span>Confidence: {item.confidence}</span>
                <span>Source: {item.source}</span>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={evOpen}
        onClose={() => setEvOpen(false)}
        title={`Supporting Evidence — ${evTitle}`}
        subtitle={evData?.source ? `${evData.source} · ${evData.total_matched} matching record(s)` : undefined}
        maxWidth="max-w-5xl"
      >
        {evData?.rows.length ? (
          <div className="overflow-x-auto rounded-xl border border-[#e5ece8]">
            <table className="w-full text-xs">
              <thead className="bg-[#f4f8f6] text-left">
                <tr>
                  {evData.columns.map((c) => <th key={c} className="px-3 py-2 font-semibold whitespace-nowrap">{c}</th>)}
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef3f0]">
                {evData.rows.map((r, i) => (
                  <tr key={i}>
                    {evData.columns.map((c) => <td key={c} className="px-3 py-2 whitespace-nowrap">{String(r[c] ?? "—")}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-[#6e7f78]">No matching records.</p>
        )}
      </Modal>
    </div>
  );
}
