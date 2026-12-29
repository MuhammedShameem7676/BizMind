"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Printer,
  ShieldCheck,
  Sparkles,
  Target,
  TrendingUp,
} from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { formatCurrency } from "@/lib/format";
import { Badge, Button, Card, EmptyState, Modal, Skeleton } from "@/components/ui";

interface ImpactResponse {
  has_data: boolean;
  message?: string;
  business_name?: string;
  industry?: string;
  currency?: string;
  period?: string;
  health_score?: number;
  score_grade?: string;
  pillars?: Array<{
    key: string;
    label: string;
    score: number;
    normalized_weight_pct: number;
    metric: string;
    formula: string;
    status: "strong" | "watch" | "critical";
  }>;
  total_estimated_upside?: number;
  opportunity_disclaimer?: string;
  opportunities?: Array<{
    id: string;
    title: string;
    category: string;
    estimated_impact: number;
    impact_type: string;
    effort: string;
    formula: string;
    assumption: string;
    action_link: string;
    action_label: string;
  }>;
  roadmap?: Array<{
    id: string;
    phase: string;
    title: string;
    detail: string;
    estimated_impact: number;
    effort: string;
    priority: "high" | "medium" | "low";
    href: string;
    cta: string;
  }>;
  executive_brief_markdown?: string;
  data_quality_avg?: number;
}

export default function RoadmapPage() {
  const { activeBusiness, toast } = useApp();
  const [data, setData] = useState<ImpactResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [completed, setCompleted] = useState<Record<string, boolean>>({});
  const [briefOpen, setBriefOpen] = useState(false);

  const storageKey = activeBusiness ? `bizmind_roadmap_done_${activeBusiness.id}` : "";

  useEffect(() => {
    if (!activeBusiness) return;
    try {
      const saved = localStorage.getItem(`bizmind_roadmap_done_${activeBusiness.id}`);
      setCompleted(saved ? JSON.parse(saved) : {});
    } catch {
      setCompleted({});
    }
    setLoading(true);
    apiFetch<ImpactResponse>(`/businesses/${activeBusiness.id}/impact`)
      .then(setData)
      .catch((err) => toast(err instanceof Error ? err.message : "Failed to load impact plan", "error"))
      .finally(() => setLoading(false));
  }, [activeBusiness?.id]);

  function toggleTask(id: string) {
    setCompleted((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      if (storageKey) {
        try {
          localStorage.setItem(storageKey, JSON.stringify(next));
        } catch {
          // ignore
        }
      }
      return next;
    });
  }

  async function copyBrief() {
    if (!data?.executive_brief_markdown) return;
    try {
      await navigator.clipboard.writeText(data.executive_brief_markdown);
      toast("Executive Brief copied to clipboard!", "success");
    } catch {
      toast("Could not access clipboard. Select and copy manually.", "error");
    }
  }

  const currency = data?.currency || activeBusiness?.currency || "INR";
  const roadmap = data?.roadmap || [];
  const doneCount = roadmap.filter((t) => completed[t.id]).length;
  const phases = ["Week 1", "Week 2", "Week 3–4"];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
              Business Health & 30-Day Action Plan
            </h1>
            <Badge variant="emerald">Formula-Backed ROI</Badge>
          </div>
          <p className="text-sm text-[#5f6f68] mt-0.5">
            Turns your verified numbers into a scored health check, quantified {currency} opportunities, and an executable 30-day plan
          </p>
        </div>
        {data?.has_data && (
          <div className="flex items-center gap-2">
            <Button variant="secondary" size="sm" onClick={() => setBriefOpen(true)}>
              <ClipboardCheck className="size-3.5" /> Executive Brief
            </Button>
          </div>
        )}
      </div>

      {loading ? (
        <Skeleton className="h-80" />
      ) : !data?.has_data ? (
        <EmptyState
          icon={<Target className="size-5" />}
          title="Upload business data to unlock your ROI & Action Plan"
          description={data?.message || "BizMind needs at least one uploaded sales, expense, or operational spreadsheet."}
          action={
            <Link href="/datasets">
              <Button>Upload Dataset <ArrowRight className="size-4" /></Button>
            </Link>
          }
        />
      ) : (
        <>
          {/* Hero Row: Health Score + Total Estimated Upside */}
          <div className="grid lg:grid-cols-12 gap-5">
            <Card className="lg:col-span-5 p-6 bg-[#0f3d2e] text-white border-[#0f3d2e] flex flex-col justify-between">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium uppercase tracking-wider text-emerald-200">
                    Overall Business Health
                  </p>
                  <p className="text-5xl font-bold tracking-tight mt-2 tabular-nums">
                    {data.health_score}
                    <span className="text-xl font-normal text-emerald-200">/100</span>
                  </p>
                </div>
                <div className="flex size-12 items-center justify-center rounded-2xl bg-white/10">
                  <Target className="size-6 text-[#34d399]" />
                </div>
              </div>
              <div className="mt-5 pt-4 border-t border-white/15 space-y-1.5">
                <p className="text-sm font-semibold text-[#6ee7b7]">{data.score_grade}</p>
                <p className="text-xs text-emerald-100/80">
                  Weighted across {data.pillars?.length} verified data pillar(s) · Missing pillars are excluded, never guessed.
                </p>
              </div>
            </Card>

            <Card className="lg:col-span-7 p-6 flex flex-col justify-between">
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold uppercase tracking-wider text-[#047857] flex items-center gap-1.5">
                    <TrendingUp className="size-4" /> Estimated Profit & Revenue Upside
                  </p>
                  <Badge variant="amber">Conservative Scenario</Badge>
                </div>
                <p className="text-4xl font-bold tracking-tight text-[#0f3d2e] mt-2 tabular-nums">
                  {formatCurrency(data.total_estimated_upside, currency)}
                </p>
                <p className="text-xs text-[#5f6f68] mt-1.5 leading-relaxed">
                  {data.opportunity_disclaimer}
                </p>
              </div>

              {/* Execution Progress */}
              <div className="mt-5 pt-4 border-t border-[#eef3f0]">
                <div className="flex items-center justify-between text-xs mb-1.5">
                  <span className="font-medium text-[#334155]">30-Day Checklist Progress</span>
                  <span className="font-semibold text-[#0f3d2e]">
                    {doneCount}/{roadmap.length} completed
                  </span>
                </div>
                <div className="h-2 w-full rounded-full bg-[#eaf0ec] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[#10b981] transition-all duration-300"
                    style={{ width: `${roadmap.length ? (doneCount / roadmap.length) * 100 : 0}%` }}
                  />
                </div>
              </div>
            </Card>
          </div>

          {/* 5-Pillar Transparent Breakdown */}
          <Card className="p-6">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h2 className="text-base font-semibold text-[#18221e]">Health Score Pillar Breakdown</h2>
                <p className="text-xs text-[#6e7f78]">Every score shows its real underlying metric, normalized weight, and exact formula</p>
              </div>
              <Badge variant="neutral">Avg Data Quality: {data.data_quality_avg}%</Badge>
            </div>
            <div className="grid sm:grid-cols-2 lg:grid-cols-5 gap-3">
              {(data.pillars || []).map((p) => (
                <div key={p.key} className="rounded-xl border border-[#e5ece8] bg-[#fafcfb] p-3.5 flex flex-col justify-between space-y-2">
                  <div>
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-xs font-semibold text-[#18221e]">{p.label}</span>
                      <Badge variant={p.status === "strong" ? "emerald" : p.status === "watch" ? "amber" : "red"} className="text-[10px]">
                        {p.normalized_weight_pct}% wt
                      </Badge>
                    </div>
                    <p className="text-2xl font-bold text-[#0f3d2e] mt-1.5 tabular-nums">{p.score}</p>
                    <div className="h-1.5 w-full rounded-full bg-[#e6eeea] overflow-hidden mt-1.5">
                      <div
                        className={`h-full rounded-full ${
                          p.status === "strong" ? "bg-[#10b981]" : p.status === "watch" ? "bg-amber-400" : "bg-red-500"
                        }`}
                        style={{ width: `${p.score}%` }}
                      />
                    </div>
                  </div>
                  <div className="text-[10px] text-[#64756e] space-y-0.5 pt-1">
                    <p className="font-medium text-[#334155]">{p.metric}</p>
                    <p className="font-mono text-[#7c8e86] truncate" title={p.formula}>{p.formula}</p>
                  </div>
                </div>
              ))}
            </div>
          </Card>

          {/* Quantified Opportunity Levers */}
          <Card className="p-6">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h2 className="text-base font-semibold text-[#18221e] flex items-center gap-2">
                  <Sparkles className="size-4 text-[#10b981]" /> Quantified Profit & Revenue Levers
                </h2>
                <p className="text-xs text-[#6e7f78]">Ranked by estimated {currency} impact — click to simulate or take immediate action</p>
              </div>
            </div>
            <div className="grid md:grid-cols-2 gap-4">
              {(data.opportunities || []).map((o) => (
                <div key={o.id} className="rounded-xl border border-[#e5ece8] bg-white p-4 flex flex-col justify-between gap-3">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <Badge variant="forest" className="text-[10px] mb-1.5">{o.category}</Badge>
                        <h3 className="text-sm font-semibold text-[#18221e]">{o.title}</h3>
                      </div>
                      <div className="text-right shrink-0">
                        <span className="text-lg font-bold text-[#047857] tabular-nums">
                          +{formatCurrency(o.estimated_impact, currency)}
                        </span>
                        <span className="block text-[10px] text-[#6e7f78]">{o.effort}</span>
                      </div>
                    </div>
                    <p className="text-[11px] font-mono text-[#0f3d2e] bg-[#f4f8f6] rounded-lg px-2.5 py-1.5 mt-2">
                      {o.formula}
                    </p>
                    <p className="text-[11px] text-[#64756e] mt-1.5">{o.assumption}</p>
                  </div>
                  <div className="flex justify-end">
                    <Link href={o.action_link}>
                      <Button variant="secondary" size="sm">
                        {o.action_label} <ArrowRight className="size-3.5" />
                      </Button>
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          </Card>

          {/* 30-Day Execution Roadmap */}
          <Card className="p-6 space-y-5">
            <div>
              <h2 className="text-base font-semibold text-[#18221e]">30-Day Prioritized Execution Roadmap</h2>
              <p className="text-xs text-[#6e7f78]">Check off tasks as you execute them — progress saves automatically for this business</p>
            </div>
            <div className="grid lg:grid-cols-3 gap-4">
              {phases.map((phase) => {
                const items = roadmap.filter((r) => r.phase === phase);
                return (
                  <div key={phase} className="rounded-xl border border-[#e5ece8] bg-[#fafcfb] p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold uppercase tracking-wider text-[#0f3d2e]">{phase}</span>
                      <Badge variant="neutral">{items.length} task(s)</Badge>
                    </div>
                    {items.length === 0 ? (
                      <p className="text-xs text-[#7c8e86] py-3">No actions queued for this phase.</p>
                    ) : (
                      items.map((t) => {
                        const isDone = !!completed[t.id];
                        return (
                          <div
                            key={t.id}
                            className={`rounded-xl border p-3.5 transition ${
                              isDone
                                ? "border-[#a7f3d0] bg-[#ecfdf5]/60 opacity-80"
                                : "border-[#e5ece8] bg-white"
                            }`}
                          >
                            <div className="flex items-start gap-2.5">
                              <button
                                type="button"
                                aria-label={`Mark ${t.title} as ${isDone ? "incomplete" : "complete"}`}
                                onClick={() => toggleTask(t.id)}
                                className="mt-0.5 cursor-pointer shrink-0"
                              >
                                <CheckCircle2
                                  className={`size-4.5 transition ${
                                    isDone ? "text-[#10b981] fill-[#ecfdf5]" : "text-[#cbd8d2] hover:text-[#10b981]"
                                  }`}
                                />
                              </button>
                              <div className="min-w-0 flex-1 space-y-1">
                                <p className={`text-xs font-semibold ${isDone ? "line-through text-[#5f6f68]" : "text-[#18221e]"}`}>
                                  {t.title}
                                </p>
                                <p className="text-[11px] text-[#64756e] leading-snug">{t.detail}</p>
                                <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5">
                                  <div className="flex items-center gap-1.5">
                                    <Badge variant={t.priority === "high" ? "red" : t.priority === "medium" ? "amber" : "neutral"} className="text-[10px]">
                                      {t.effort}
                                    </Badge>
                                    {t.estimated_impact > 0 && (
                                      <span className="text-[10px] font-semibold text-[#047857]">
                                        ~{formatCurrency(t.estimated_impact, currency)}
                                      </span>
                                    )}
                                  </div>
                                  <Link href={t.href} className="text-[11px] font-medium text-[#0f3d2e] hover:text-[#10b981] whitespace-nowrap">
                                    {t.cta} →
                                  </Link>
                                </div>
                              </div>
                            </div>
                          </div>
                        );
                      })
                    )}
                  </div>
                );
              })}
            </div>
            <div className="flex items-center gap-2 text-[11px] text-[#6e7f78] pt-1">
              <ShieldCheck className="size-3.5 text-[#10b981]" />
              Every figure above is deterministically computed from your verified sheets with transparent formulas — zero invented numbers.
            </div>
          </Card>
        </>
      )}

      {/* Executive Brief Modal */}
      <Modal
        open={briefOpen}
        onClose={() => setBriefOpen(false)}
        title="Executive Boardroom Brief"
        subtitle="Ready to copy into a slide deck, email, or judge summary"
        maxWidth="max-w-3xl"
      >
        <div className="space-y-4">
          <div className="flex justify-end gap-2">
            <Button variant="secondary" size="sm" onClick={copyBrief}>
              <Copy className="size-3.5" /> Copy Markdown
            </Button>
            <Button size="sm" onClick={() => window.print()}>
              <Printer className="size-3.5" /> Print / Save PDF
            </Button>
          </div>
          <pre className="whitespace-pre-wrap rounded-xl border border-[#e5ece8] bg-[#f8fbf9] p-5 text-xs font-mono text-[#18221e] leading-relaxed">
            {data?.executive_brief_markdown || ""}
          </pre>
        </div>
      </Modal>
    </div>
  );
}
