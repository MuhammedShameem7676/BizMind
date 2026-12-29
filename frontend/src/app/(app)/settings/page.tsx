"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, KeyRound, ShieldCheck, XCircle, Zap } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import type { AIProviderInfo, AISettingsResponse } from "@/lib/types";
import { Badge, Button, Card, Input, Select, Skeleton } from "@/components/ui";

export default function SettingsPage() {
  const { toast } = useApp();
  const [data, setData] = useState<AISettingsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [models, setModels] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<string | null>(null);
  const [testing, setTesting] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    try {
      const res = await apiFetch<AISettingsResponse>("/settings/ai/providers");
      setData(res);
      const m: Record<string, string> = {};
      for (const p of res.providers) m[p.provider] = p.selected_model;
      setModels(m);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load AI settings", "error");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function saveProvider(p: AIProviderInfo, setActive = true) {
    setSaving(p.provider);
    try {
      const body: Record<string, unknown> = {
        provider: p.provider,
        selected_model: models[p.provider] || p.selected_model,
        set_active: setActive,
      };
      if (keys[p.provider] !== undefined && keys[p.provider].trim() !== "") {
        body.api_key = keys[p.provider].trim();
      }
      await apiFetch("/settings/ai/providers", {
        method: "PUT",
        body: JSON.stringify(body),
      });
      setKeys((prev) => ({ ...prev, [p.provider]: "" }));
      toast(`${p.label} configuration saved securely on backend.`, "success");
      await load();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Save failed", "error");
    } finally {
      setSaving(null);
    }
  }

  async function testConnection(p: AIProviderInfo) {
    setTesting(p.provider);
    try {
      const res = await apiFetch<{ ok: boolean; latency_ms: number; error?: string; reply?: string }>(
        "/settings/ai/test",
        {
          method: "POST",
          body: JSON.stringify({
            provider: p.provider,
            api_key: keys[p.provider]?.trim() || undefined,
            model: models[p.provider] || p.selected_model,
          }),
        }
      );
      if (res.ok) {
        toast(`${p.label} connected! Latency: ${res.latency_ms}ms`, "success");
      } else {
        toast(`${p.label} test failed: ${res.error}`, "error");
      }
      await load();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Connection test error", "error");
    } finally {
      setTesting(null);
    }
  }

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
          AI Provider Settings
        </h1>
        <p className="text-sm text-[#5f6f68] mt-0.5">
          Configure Google Gemini (primary default), OpenAI, or Groq with backend-only encrypted API keys
        </p>
      </div>

      {data?.privacy_disclosure && (
        <div className="flex items-start gap-2.5 rounded-xl border border-[#a7f3d0] bg-[#ecfdf5]/70 px-4 py-3 text-xs text-[#065f46]">
          <ShieldCheck className="size-4 shrink-0 mt-0.5" />
          <span>{data.privacy_disclosure}</span>
        </div>
      )}

      {loading ? (
        <Skeleton className="h-64" />
      ) : (
        <>
          <div className="grid gap-4">
            {data?.providers.map((p) => (
              <Card key={p.provider} className={`p-6 space-y-4 ${p.is_active ? "ring-2 ring-[#10b981]/40 border-[#10b981]" : ""}`}>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <div className="flex size-9 items-center justify-center rounded-xl bg-[#f0f6f3] text-[#0f3d2e]">
                      <KeyRound className="size-4" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h2 className="text-base font-semibold text-[#18221e]">{p.label}</h2>
                        {p.is_primary_default && <Badge variant="forest">Primary Default</Badge>}
                        {p.is_active && <Badge variant="emerald">Active Provider</Badge>}
                      </div>
                      <p className="text-[11px] text-[#6e7f78]">
                        {p.has_key
                          ? `Key stored (${p.key_source}): ${p.masked_key}`
                          : "Not configured — set backend env var or enter key below"}
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {p.last_status === "ok" ? (
                      <Badge variant="emerald"><CheckCircle2 className="size-3" /> Verified</Badge>
                    ) : p.last_status === "error" ? (
                      <Badge variant="red"><XCircle className="size-3" /> Error</Badge>
                    ) : (
                      <Badge variant="neutral">{p.last_status}</Badge>
                    )}
                  </div>
                </div>

                <div className="grid sm:grid-cols-12 gap-3">
                  <div className="sm:col-span-6">
                    <label className="block text-[11px] font-medium text-[#54655e] mb-1">
                      API Key (write-only, encrypted at rest)
                    </label>
                    <Input
                      type="password"
                      placeholder={p.has_key ? "Enter new key to replace..." : `Paste ${p.label} API key...`}
                      value={keys[p.provider] || ""}
                      onChange={(e) => setKeys((prev) => ({ ...prev, [p.provider]: e.target.value }))}
                    />
                  </div>
                  <div className="sm:col-span-6">
                    <label className="block text-[11px] font-medium text-[#54655e] mb-1">Model</label>
                    <Select
                      value={models[p.provider] || p.selected_model}
                      onChange={(e) => setModels((prev) => ({ ...prev, [p.provider]: e.target.value }))}
                      className="w-full"
                    >
                      {p.available_models.map((m) => (
                        <option key={m.id} value={m.id}>{m.label}</option>
                      ))}
                    </Select>
                  </div>
                </div>

                {p.last_error && (
                  <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
                    Last error: {p.last_error}
                  </p>
                )}

                <div className="flex flex-wrap gap-2">
                  <Button size="sm" loading={saving === p.provider} onClick={() => saveProvider(p, true)}>
                    Save & Set Active
                  </Button>
                  <Button size="sm" variant="secondary" loading={testing === p.provider} onClick={() => testConnection(p)}>
                    <Zap className="size-3.5" /> Test Connection
                  </Button>
                </div>
              </Card>
            ))}
          </div>

          {/* Usage Tracking */}
          {data && (
            <Card className="p-6 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-[#18221e]">Usage & Latency Tracking</h2>
                <div className="flex flex-wrap gap-2">
                  <Badge variant="neutral">Calls: {data.usage_summary.total_calls}</Badge>
                  <Badge variant="neutral">Tokens: {data.usage_summary.total_tokens.toLocaleString()}</Badge>
                  <Badge variant="neutral">Avg Latency: {data.usage_summary.avg_latency_ms}ms</Badge>
                  <Badge variant={data.usage_summary.error_count > 0 ? "red" : "emerald"}>
                    Errors: {data.usage_summary.error_count}
                  </Badge>
                </div>
              </div>
              {data.recent_logs.length === 0 ? (
                <p className="text-xs text-[#6e7f78]">No AI API calls recorded yet.</p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="border-b border-[#eef3f0] text-left text-[10px] uppercase tracking-wider text-[#6e7f78]">
                      <tr>
                        <th className="py-2">Provider</th>
                        <th className="py-2">Model</th>
                        <th className="py-2">Task</th>
                        <th className="py-2 text-right">Tokens</th>
                        <th className="py-2 text-right">Latency</th>
                        <th className="py-2 text-right">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#f2f6f4]">
                      {data.recent_logs.map((l) => (
                        <tr key={l.id}>
                          <td className="py-2 font-medium capitalize">{l.provider}</td>
                          <td className="py-2 font-mono text-[11px]">{l.model}</td>
                          <td className="py-2">{l.task_type}</td>
                          <td className="py-2 text-right font-mono">{l.total_tokens}</td>
                          <td className="py-2 text-right font-mono">{l.latency_ms}ms</td>
                          <td className="py-2 text-right">
                            <Badge variant={l.success ? "emerald" : "red"}>{l.success ? "OK" : "Failed"}</Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          )}
        </>
      )}
    </div>
  );
}
