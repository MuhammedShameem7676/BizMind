"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  GitBranch,
  RotateCcw,
  Search,
  Sparkles,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import { formatBytes } from "@/lib/format";
import type { ConceptOption, Dataset, DatasetSheet } from "@/lib/types";
import { Badge, Button, Card, EmptyState, Input, Modal, Select, Skeleton } from "@/components/ui";

interface Relationship {
  source_label: string;
  source_column: string;
  target_label: string;
  target_column: string;
  shared_concept: string;
  overlap_count: number;
  overlap_ratio: number;
  confidence: number;
  note: string;
}

export default function DatasetsPage() {
  const { activeBusiness, refreshModules, toast } = useApp();
  const fileRef = useRef<HTMLInputElement>(null);

  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [concepts, setConcepts] = useState<ConceptOption[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [relationships, setRelationships] = useState<Relationship[]>([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);

  // Active sheet for mapping
  const [activeDsId, setActiveDsId] = useState<string | null>(null);
  const [activeSheet, setActiveSheet] = useState<DatasetSheet | null>(null);
  const [draftMappings, setDraftMappings] = useState<Record<string, string>>({});
  const [draftLabels, setDraftLabels] = useState<Record<string, string>>({});
  const [draftCategory, setDraftCategory] = useState<string>("other");
  const [savingMap, setSavingMap] = useState(false);
  const [interpretingAI, setInterpretingAI] = useState(false);

  // Clean Data modal state
  const [cleanOpen, setCleanOpen] = useState(false);
  const [cleanOpts, setCleanOpts] = useState({
    remove_duplicates: true,
    drop_missing_dates: false,
    drop_missing_revenue: false,
    trim_whitespace: true,
    normalize_text_case: "none",
    numeric_fill_strategy: "none",
  });
  const [cleanPreview, setCleanPreview] = useState<{
    rows_before: number;
    rows_after: number;
    rows_removed: number;
    duplicates_removed: number;
    missing_dates_dropped: number;
    missing_revenue_dropped: number;
    cells_trimmed: number;
    numeric_cells_filled: number;
    data_quality_score_after: number;
    actions_taken: string[];
  } | null>(null);
  const [cleaningBusy, setCleaningBusy] = useState(false);
  const [restoring, setRestoring] = useState(false);

  // Records preview modal
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewSearch, setPreviewSearch] = useState("");
  const [previewData, setPreviewData] = useState<{ columns: string[]; rows: Record<string, unknown>[]; total: number; sheet_name: string } | null>(null);

  const loadAll = useCallback(async () => {
    if (!activeBusiness) return;
    setLoading(true);
    try {
      const [dsList, cRes, rRes] = await Promise.all([
        apiFetch<Dataset[]>(`/businesses/${activeBusiness.id}/datasets`),
        apiFetch<{ concepts: ConceptOption[]; categories: string[] }>(
          `/businesses/${activeBusiness.id}/datasets/concepts`
        ),
        apiFetch<{ relationships: Relationship[] }>(
          `/businesses/${activeBusiness.id}/datasets/relationships`
        ),
      ]);
      setDatasets(dsList);
      setConcepts(cRes.concepts);
      setCategories(cRes.categories);
      setRelationships(rRes.relationships);
      if (dsList.length > 0 && dsList[0].sheets.length > 0 && !activeSheet) {
        selectSheet(dsList[0].id, dsList[0].sheets[0]);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to load datasets", "error");
    } finally {
      setLoading(false);
    }
  }, [activeBusiness, toast]);

  useEffect(() => {
    setActiveSheet(null);
    loadAll();
  }, [activeBusiness?.id]);

  function selectSheet(dsId: string, sh: DatasetSheet) {
    setActiveDsId(dsId);
    setActiveSheet(sh);
    setDraftCategory(sh.category);
    const m: Record<string, string> = {};
    const l: Record<string, string> = {};
    for (const c of sh.columns) {
      m[c.id] = c.confirmed_concept || c.suggested_concept || "other";
      l[c.id] = c.custom_label || "";
    }
    setDraftMappings(m);
    setDraftLabels(l);
  }

  async function handleFiles(files: FileList | null) {
    if (!files?.length || !activeBusiness) return;
    setUploading(true);
    try {
      for (const file of Array.from(files)) {
        const fd = new FormData();
        fd.append("file", file);
        const ds = await apiFetch<Dataset>(`/businesses/${activeBusiness.id}/datasets/upload`, {
          method: "POST",
          body: fd,
        });
        toast(`Profiled '${ds.original_filename}' (${ds.sheet_count} sheet(s)). Review mappings below!`, "success");
        if (ds.sheets.length > 0) selectSheet(ds.id, ds.sheets[0]);
      }
      await loadAll();
      await refreshModules();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Upload failed", "error");
    } finally {
      setUploading(false);
    }
  }

  async function handleConfirmMapping() {
    if (!activeBusiness || !activeDsId || !activeSheet) return;
    setSavingMap(true);
    try {
      await apiFetch(
        `/businesses/${activeBusiness.id}/datasets/${activeDsId}/sheets/${activeSheet.id}/confirm-mapping`,
        {
          method: "POST",
          body: JSON.stringify({
            category: draftCategory,
            mappings: activeSheet.columns.map((c) => ({
              column_id: c.id,
              confirmed_concept: draftMappings[c.id] || "other",
              custom_label: draftLabels[c.id] || null,
            })),
          }),
        }
      );
      toast("Column mappings confirmed, validated & saved to memory!", "success");
      await loadAll();
      await refreshModules();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Failed to save mappings", "error");
    } finally {
      setSavingMap(false);
    }
  }

  async function handleReinterpretAI() {
    if (!activeBusiness || !activeDsId || !activeSheet) return;
    setInterpretingAI(true);
    try {
      const res = await apiFetch<{
        ai_interpretation: { ai_status?: string; provider?: string; error?: string; summary?: string };
        columns_updated: number;
      }>(`/businesses/${activeBusiness.id}/datasets/${activeDsId}/sheets/${activeSheet.id}/interpret`, {
        method: "POST",
      });
      if (res.ai_interpretation.ai_status === "ok") {
        toast(`AI interpreted ${res.columns_updated} columns via ${res.ai_interpretation.provider}!`, "success");
      } else {
        toast(res.ai_interpretation.error || "AI interpretation unavailable", "error");
      }
      await loadAll();
      await refreshModules();
    } catch (err) {
      toast(err instanceof Error ? err.message : "AI interpretation failed", "error");
    } finally {
      setInterpretingAI(false);
    }
  }

  async function runClean(dryRun: boolean) {
    if (!activeBusiness || !activeDsId || !activeSheet) return;
    setCleaningBusy(true);
    try {
      const res = await apiFetch<{
        applied: boolean;
        summary: {
          rows_before: number;
          rows_after: number;
          rows_removed: number;
          duplicates_removed: number;
          missing_dates_dropped: number;
          missing_revenue_dropped: number;
          cells_trimmed: number;
          numeric_cells_filled: number;
          data_quality_score_after: number;
          actions_taken: string[];
        };
      }>(`/businesses/${activeBusiness.id}/datasets/${activeDsId}/sheets/${activeSheet.id}/clean`, {
        method: "POST",
        body: JSON.stringify({ ...cleanOpts, dry_run: dryRun }),
      });
      setCleanPreview(res.summary);
      if (!dryRun) {
        toast(
          `Cleaned '${activeSheet.sheet_name}': ${res.summary.rows_before} → ${res.summary.rows_after} rows (quality ${res.summary.data_quality_score_after}%). Original file preserved!`,
          "success"
        );
        setCleanOpen(false);
        await loadAll();
        await refreshModules();
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Cleaning failed", "error");
    } finally {
      setCleaningBusy(false);
    }
  }

  async function handleRestoreOriginal() {
    if (!activeBusiness || !activeDsId || !activeSheet) return;
    if (!confirm(`Restore '${activeSheet.sheet_name}' back to the untouched original raw file?`)) return;
    setRestoring(true);
    try {
      const res = await apiFetch<{ row_count: number; data_quality_score: number }>(
        `/businesses/${activeBusiness.id}/datasets/${activeDsId}/sheets/${activeSheet.id}/restore`,
        { method: "POST" }
      );
      toast(`Restored original file (${res.row_count} rows, quality ${res.data_quality_score}%).`, "info");
      setCleanPreview(null);
      await loadAll();
      await refreshModules();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Restore failed", "error");
    } finally {
      setRestoring(false);
    }
  }

  async function handleDelete(dsId: string, name: string) {
    if (!activeBusiness || !confirm(`Delete dataset '${name}' and its processed copies?`)) return;
    try {
      await apiFetch(`/businesses/${activeBusiness.id}/datasets/${dsId}`, { method: "DELETE" });
      toast("Dataset deleted", "info");
      setActiveSheet(null);
      await loadAll();
      await refreshModules();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Delete failed", "error");
    }
  }

  async function openPreview(search = "") {
    if (!activeBusiness || !activeDsId || !activeSheet) return;
    setPreviewOpen(true);
    try {
      const qs = new URLSearchParams({ page: "1", page_size: "40" });
      if (search) qs.set("search", search);
      const res = await apiFetch<{ columns: string[]; rows: Record<string, unknown>[]; total: number; sheet_name: string }>(
        `/businesses/${activeBusiness.id}/datasets/${activeDsId}/sheets/${activeSheet.id}/records?${qs.toString()}`
      );
      setPreviewData(res);
    } catch {
      toast("Failed to preview records", "error");
    }
  }

  if (!activeBusiness) {
    return (
      <EmptyState
        icon={<Database className="size-5" />}
        title="Select a business first"
        description="Create or select a business profile to upload spreadsheets."
      />
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
          Universal Dataset Engine & Mapping
        </h1>
        <p className="text-sm text-[#5f6f68] mt-0.5">
          Upload CSV, XLSX, or XLS files from any industry. Raw files remain immutable; confirmed mappings are remembered for future uploads.
        </p>
      </div>

      {/* Dropzone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragActive(false);
          handleFiles(e.dataTransfer.files);
        }}
        className={`rounded-2xl border-2 border-dashed p-8 text-center transition ${
          dragActive
            ? "border-[#10b981] bg-[#ecfdf5]"
            : "border-[#cbd8d2] bg-white hover:border-[#0f3d2e]/50"
        }`}
      >
        <input
          ref={fileRef}
          type="file"
          multiple
          accept=".csv,.xlsx,.xls,.xlsm"
          className="hidden"
          onChange={(e) => handleFiles(e.target.files)}
        />
        <div className="mx-auto mb-3 flex size-12 items-center justify-center rounded-2xl bg-[#f0f6f3] text-[#0f3d2e]">
          <UploadCloud className="size-6" />
        </div>
        <h3 className="text-base font-semibold text-[#18221e]">
          Drop Excel or CSV files here
        </h3>
        <p className="text-xs text-[#6e7f78] mt-1">
          Multi-sheet Excel workbooks supported · Any column names · No template redesign needed
        </p>
        <div className="mt-4">
          <Button loading={uploading} onClick={() => fileRef.current?.click()}>
            Select Files to Upload
          </Button>
        </div>
      </div>

      {loading && !datasets.length ? (
        <Skeleton className="h-48" />
      ) : (
        <div className="grid lg:grid-cols-12 gap-5 items-start">
          {/* Left: Uploaded Files & Sheets */}
          <div className="lg:col-span-4 space-y-4">
            <Card className="p-4 space-y-3">
              <h2 className="text-sm font-semibold text-[#18221e]">
                Uploaded Datasets ({datasets.length})
              </h2>
              {datasets.length === 0 ? (
                <p className="text-xs text-[#6e7f78] py-4">No files uploaded yet.</p>
              ) : (
                datasets.map((ds) => (
                  <div key={ds.id} className="rounded-xl border border-[#e5ece8] p-3 space-y-2 bg-[#fafcfb]">
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-2 min-w-0">
                        <FileSpreadsheet className="size-4 text-[#0f3d2e] mt-0.5 shrink-0" />
                        <div className="min-w-0">
                          <p className="truncate text-xs font-semibold text-[#18221e]">
                            {ds.original_filename}
                          </p>
                          <p className="text-[10px] text-[#6e7f78]">
                            {formatBytes(ds.file_size_bytes)} · {ds.sheet_count} sheet(s) · Original saved safely
                          </p>
                        </div>
                      </div>
                      <button
                        onClick={() => handleDelete(ds.id, ds.original_filename)}
                        className="text-[#94a3b8] hover:text-red-600 cursor-pointer"
                        title="Delete dataset"
                      >
                        <Trash2 className="size-3.5" />
                      </button>
                    </div>
                    <div className="space-y-1">
                      {ds.sheets.map((sh) => {
                        const selected = activeSheet?.id === sh.id;
                        return (
                          <button
                            key={sh.id}
                            onClick={() => selectSheet(ds.id, sh)}
                            className={`w-full flex items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition cursor-pointer ${
                              selected
                                ? "bg-[#0f3d2e] text-white"
                                : "bg-white border border-[#e5ece8] text-[#334155] hover:bg-[#f1f6f3]"
                            }`}
                          >
                            <div className="min-w-0">
                              <p className="truncate font-medium">{sh.sheet_name}</p>
                              <p className={`text-[10px] ${selected ? "text-emerald-200" : "text-[#6e7f78]"}`}>
                                {sh.row_count} rows · {sh.category}
                              </p>
                            </div>
                            {sh.mapping_confirmed ? (
                              <CheckCircle2 className={`size-3.5 shrink-0 ${selected ? "text-[#34d399]" : "text-[#10b981]"}`} />
                            ) : (
                              <AlertTriangle className="size-3.5 shrink-0 text-amber-500" />
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ))
              )}
            </Card>

            {/* Discovered Relationships */}
            {relationships.length > 0 && (
              <Card className="p-4 space-y-2.5">
                <div className="flex items-center gap-2">
                  <GitBranch className="size-4 text-[#0f3d2e]" />
                  <h2 className="text-sm font-semibold text-[#18221e]">
                    Detected Relationships
                  </h2>
                </div>
                <p className="text-[11px] text-[#6e7f78]">
                  Potential join keys discovered via semantic concept & value overlap (never auto-merged).
                </p>
                {relationships.slice(0, 6).map((r, i) => (
                  <div key={i} className="rounded-xl border border-[#e8efeb] bg-[#f8fbf9] p-2.5 text-[11px]">
                    <div className="flex items-center justify-between">
                      <Badge variant="emerald">{r.shared_concept}</Badge>
                      <span className="font-mono text-[#0f3d2e]">{Math.round(r.confidence * 100)}%</span>
                    </div>
                    <p className="mt-1.5 text-[#334155]">
                      <strong>{r.source_column}</strong> ({r.source_label}) ↔ <strong>{r.target_column}</strong> ({r.target_label})
                    </p>
                    <p className="text-[#6e7f78] mt-0.5">{r.note}</p>
                  </div>
                ))}
              </Card>
            )}
          </div>

          {/* Right: Sheet Profile, Mapping Editor, Validation */}
          <div className="lg:col-span-8 space-y-4">
            {activeSheet ? (
              <>
                <Card className="p-5">
                  <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-[#eef3f0]">
                    <div>
                      <div className="flex items-center gap-2">
                        <h2 className="text-lg font-semibold text-[#0f3d2e]">
                          {activeSheet.sheet_name}
                        </h2>
                        <Badge variant={activeSheet.mapping_confirmed ? "emerald" : "amber"}>
                          {activeSheet.mapping_confirmed ? "Mapping Confirmed" : "Review Suggested Mapping"}
                        </Badge>
                        {(activeSheet.profile_json?.cleaning_log?.length ?? 0) > 0 && (
                          <Badge variant="blue">
                            Cleaned ({activeSheet.profile_json.cleaning_log!.length}×)
                          </Badge>
                        )}
                      </div>
                      <p className="text-xs text-[#6e7f78] mt-1">
                        {activeSheet.row_count} rows · {activeSheet.column_count} cols · Quality Score:{" "}
                        <strong className="text-[#0f3d2e]">{activeSheet.data_quality_score}/100</strong>
                        {activeSheet.date_range_start && (
                          <> · Dates: {activeSheet.date_range_start} → {activeSheet.date_range_end}</>
                        )}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Select
                        aria-label="Sheet business category"
                        value={draftCategory}
                        onChange={(e) => setDraftCategory(e.target.value)}
                        className="h-9 text-xs"
                      >
                        {categories.map((cat) => (
                          <option key={cat} value={cat}>
                            Category: {cat.charAt(0).toUpperCase() + cat.slice(1)}
                          </option>
                        ))}
                      </Select>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => {
                          setCleanPreview(null);
                          setCleanOpen(true);
                        }}
                      >
                        <Sparkles className="size-3.5 text-[#10b981]" /> Clean Data
                      </Button>
                      {(activeSheet.profile_json?.cleaning_log?.length ?? 0) > 0 && (
                        <Button
                          variant="ghost"
                          size="sm"
                          loading={restoring}
                          onClick={handleRestoreOriginal}
                        >
                          <RotateCcw className="size-3.5" /> Restore Original
                        </Button>
                      )}
                      <Button variant="secondary" size="sm" loading={interpretingAI} onClick={handleReinterpretAI}>
                        AI Re-Interpret
                      </Button>
                      <Button variant="secondary" size="sm" onClick={() => openPreview()}>
                        Preview Rows
                      </Button>
                      <Button size="sm" loading={savingMap} onClick={handleConfirmMapping}>
                        Confirm & Validate
                      </Button>
                    </div>
                  </div>

                  {/* Mini quality stats */}
                  <div className="grid grid-cols-3 gap-3 py-4 border-b border-[#eef3f0]">
                    <div className="rounded-xl bg-[#f7faf8] p-3">
                      <p className="text-[11px] text-[#6e7f78]">Missing Cells</p>
                      <p className="text-base font-semibold text-[#18221e]">{activeSheet.missing_cell_count}</p>
                    </div>
                    <div className="rounded-xl bg-[#f7faf8] p-3">
                      <p className="text-[11px] text-[#6e7f78]">Duplicate Rows</p>
                      <p className="text-base font-semibold text-[#18221e]">{activeSheet.duplicate_count}</p>
                    </div>
                    <div className="rounded-xl bg-[#f7faf8] p-3">
                      <p className="text-[11px] text-[#6e7f78]">Data Quality</p>
                      <p className="text-base font-semibold text-[#0f3d2e]">{activeSheet.data_quality_score}%</p>
                    </div>
                  </div>

                  {/* AI Semantic Interpretation Summary */}
                  {activeSheet.profile_json?.ai_interpretation && (
                    <div className={`mt-4 rounded-xl border p-3.5 text-xs ${
                      activeSheet.profile_json.ai_interpretation.ai_status === "ok"
                        ? "border-[#a7f3d0] bg-[#ecfdf5]/60 text-[#065f46]"
                        : activeSheet.profile_json.ai_interpretation.ai_status === "error"
                        ? "border-red-200 bg-red-50 text-red-800"
                        : "border-amber-200 bg-amber-50 text-amber-900"
                    }`}>
                      <div className="flex flex-wrap items-center justify-between gap-2 font-semibold mb-1">
                        <span>
                          {activeSheet.profile_json.ai_interpretation.ai_status === "ok"
                            ? `AI Semantic Interpretation (${activeSheet.profile_json.ai_interpretation.provider?.toUpperCase()} · ${activeSheet.profile_json.ai_interpretation.model})`
                            : activeSheet.profile_json.ai_interpretation.ai_status === "error"
                            ? "AI Interpretation Failed — Heuristic Matching Used"
                            : "AI Not Configured — Heuristic Matching Used"}
                        </span>
                        {activeSheet.profile_json.ai_interpretation.latency_ms ? (
                          <span className="font-mono text-[10px]">
                            {activeSheet.profile_json.ai_interpretation.latency_ms}ms
                          </span>
                        ) : null}
                      </div>
                      <p>
                        {activeSheet.profile_json.ai_interpretation.summary ||
                          activeSheet.profile_json.ai_interpretation.error}
                      </p>
                    </div>
                  )}

                  {/* Interactive Column Mapping Table */}
                  <div className="overflow-x-auto mt-4">
                    <table className="w-full text-xs">
                      <thead className="text-left text-[10px] uppercase tracking-wider text-[#6e7f78] border-b border-[#eef3f0]">
                        <tr>
                          <th className="py-2 pr-3">Column & Type</th>
                          <th className="py-2 px-3">Sample Values</th>
                          <th className="py-2 px-3">Confidence</th>
                          <th className="py-2 pl-3">Mapped Business Concept</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#f2f6f4]">
                        {activeSheet.columns.map((col) => (
                          <tr key={col.id} className="align-top hover:bg-[#fafcfb]">
                            <td className="py-3 pr-3">
                              <p className="font-semibold text-[#18221e]">{col.original_name}</p>
                              <div className="flex flex-wrap items-center gap-1 mt-1">
                                <Badge variant="neutral" className="text-[10px]">{col.detected_dtype}</Badge>
                                {col.missing_count > 0 && (
                                  <Badge variant="amber" className="text-[10px]">
                                    {col.missing_pct}% null
                                  </Badge>
                                )}
                              </div>
                            </td>
                            <td className="py-3 px-3 max-w-[200px]">
                              <p className="text-[#54655e] truncate">
                                {col.sample_values.slice(0, 3).map((v) => String(v)).join(", ") || "—"}
                              </p>
                              {col.reasoning && (
                                <p className="text-[10px] text-[#84958e] mt-1 line-clamp-2">
                                  {col.reasoning}
                                </p>
                              )}
                            </td>
                            <td className="py-3 px-3 w-[100px]">
                              <div className="flex items-center gap-1.5">
                                <div className="h-1.5 flex-1 rounded-full bg-[#e6eeea] overflow-hidden">
                                  <div
                                    className={`h-full rounded-full ${
                                      col.confidence >= 0.8
                                        ? "bg-[#10b981]"
                                        : col.confidence >= 0.55
                                        ? "bg-amber-400"
                                        : "bg-[#94a3b8]"
                                    }`}
                                    style={{ width: `${Math.round(col.confidence * 100)}%` }}
                                  />
                                </div>
                                <span className="font-mono text-[10px] text-[#42524b]">
                                  {Math.round(col.confidence * 100)}%
                                </span>
                              </div>
                            </td>
                            <td className="py-3 pl-3 pr-2">
                              <Select
                                aria-label={`Mapped business concept for ${col.original_name}`}
                                value={draftMappings[col.id] || "other"}
                                onChange={(e) =>
                                  setDraftMappings((prev) => ({ ...prev, [col.id]: e.target.value }))
                                }
                                className="h-8 text-xs w-full min-w-[180px]"
                              >
                                {concepts.map((opt) => (
                                  <option key={opt.id} value={opt.id}>
                                    {opt.label}
                                  </option>
                                ))}
                              </Select>
                              {draftMappings[col.id] === "other" && (
                                <Input
                                  placeholder="Optional custom field name..."
                                  value={draftLabels[col.id] || ""}
                                  onChange={(e) =>
                                    setDraftLabels((prev) => ({ ...prev, [col.id]: e.target.value }))
                                  }
                                  className="h-7 mt-1.5 text-[11px]"
                                />
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Card>

                {/* Pandera Validation Results */}
                <Card className="p-5">
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="text-sm font-semibold text-[#18221e]">
                      Automated Data Health Check
                    </h3>
                    <Badge
                      variant={
                        activeSheet.validation_json?.status === "valid"
                          ? "emerald"
                          : activeSheet.validation_json?.status === "warnings"
                          ? "amber"
                          : "red"
                      }
                    >
                      Score: {activeSheet.validation_json?.score ?? activeSheet.data_quality_score}/100
                    </Badge>
                  </div>
                  <div className="grid sm:grid-cols-2 gap-2.5">
                    {(activeSheet.validation_json?.checks || []).map((ch, i) => (
                      <div key={i} className="rounded-xl border border-[#e8efeb] bg-[#fafcfb] p-3 flex items-start gap-2">
                        {ch.status === "pass" ? (
                          <CheckCircle2 className="size-4 text-[#10b981] shrink-0 mt-0.5" />
                        ) : (
                          <AlertTriangle className={`size-4 shrink-0 mt-0.5 ${ch.status === "warn" ? "text-amber-500" : "text-red-500"}`} />
                        )}
                        <div className="text-xs">
                          <p className="font-semibold text-[#18221e]">{ch.name}</p>
                          <p className="text-[#64756e] mt-0.5">{ch.detail}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                </Card>
              </>
            ) : (
              <EmptyState
                icon={<FileSpreadsheet className="size-5" />}
                title="Select a sheet to inspect"
                description="Choose an uploaded file sheet on the left to review column mappings and validation checks."
              />
            )}
          </div>
        </div>
      )}

      {/* Interactive Data Cleaning Modal */}
      <Modal
        open={cleanOpen}
        onClose={() => setCleanOpen(false)}
        title={`Clean Data — ${activeSheet?.sheet_name || ""}`}
        subtitle="Applies only to the processed copy. Your original uploaded file stays 100% untouched and can be restored anytime."
        maxWidth="max-w-xl"
      >
        <div className="space-y-4">
          <div className="space-y-2.5 text-sm">
            {[
              {
                key: "remove_duplicates" as const,
                title: "Remove exact duplicate rows",
                desc: `Currently ${activeSheet?.duplicate_count ?? 0} exact duplicate row(s) detected.`,
              },
              {
                key: "trim_whitespace" as const,
                title: "Trim extra spaces & blanks",
                desc: "Removes leading/trailing spaces and collapses repeated spaces in text fields.",
              },
              {
                key: "drop_missing_dates" as const,
                title: "Drop rows with missing or invalid Date",
                desc: "Only opt in if rows without valid dates should be excluded from analysis.",
              },
              {
                key: "drop_missing_revenue" as const,
                title: "Drop rows with missing or invalid Revenue",
                desc: "Only opt in if rows without valid sales amounts should be removed.",
              },
            ].map((opt) => (
              <label
                key={opt.key}
                className="flex items-start gap-3 rounded-xl border border-[#e5ece8] bg-[#fafcfb] p-3 cursor-pointer hover:border-[#10b981]/60 transition"
              >
                <input
                  type="checkbox"
                  checked={cleanOpts[opt.key]}
                  onChange={(e) => {
                    setCleanOpts((prev) => ({ ...prev, [opt.key]: e.target.checked }));
                    setCleanPreview(null);
                  }}
                  className="mt-0.5 size-4 accent-[#0f3d2e]"
                />
                <div>
                  <p className="text-xs font-semibold text-[#18221e]">{opt.title}</p>
                  <p className="text-[11px] text-[#6e7f78]">{opt.desc}</p>
                </div>
              </label>
            ))}
          </div>

          <div className="grid sm:grid-cols-2 gap-3 pt-1">
            <div>
              <label className="block text-xs font-medium text-[#42524b] mb-1">
                Standardize Text Case (Catalog Fields)
              </label>
              <Select
                aria-label="Standardize text case"
                value={cleanOpts.normalize_text_case}
                onChange={(e) => {
                  setCleanOpts((prev) => ({ ...prev, normalize_text_case: e.target.value }));
                  setCleanPreview(null);
                }}
                className="w-full h-9 text-xs"
              >
                <option value="none">Keep original casing</option>
                <option value="title">Title Case (e.g. Whole Milk)</option>
                <option value="lower">lowercase</option>
                <option value="upper">UPPERCASE</option>
              </Select>
            </div>
            <div>
              <label className="block text-xs font-medium text-[#42524b] mb-1">
                Fill Blank Numbers (Explicit Rule)
              </label>
              <Select
                aria-label="Fill blank numeric values"
                value={cleanOpts.numeric_fill_strategy}
                onChange={(e) => {
                  setCleanOpts((prev) => ({ ...prev, numeric_fill_strategy: e.target.value }));
                  setCleanPreview(null);
                }}
                className="w-full h-9 text-xs"
              >
                <option value="none">Leave blanks empty (Recommended)</option>
                <option value="median">Fill with column median</option>
                <option value="mean">Fill with column average (mean)</option>
                <option value="zero">Fill with 0</option>
              </Select>
            </div>
          </div>

          {cleanPreview && (
            <div className="rounded-xl border border-[#a7f3d0] bg-[#ecfdf5]/70 p-4 space-y-2 text-xs text-[#065f46]">
              <div className="flex items-center justify-between font-semibold">
                <span>Preview Impact (not applied yet)</span>
                <Badge variant="emerald">
                  Quality → {cleanPreview.data_quality_score_after}%
                </Badge>
              </div>
              <p>
                Rows: <strong>{cleanPreview.rows_before}</strong> → <strong>{cleanPreview.rows_after}</strong>{" "}
                ({cleanPreview.rows_removed} removed) · Cells trimmed: <strong>{cleanPreview.cells_trimmed}</strong> · Numeric blanks filled: <strong>{cleanPreview.numeric_cells_filled}</strong>
              </p>
              <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                {cleanPreview.actions_taken.map((a, i) => <li key={i}>{a}</li>)}
              </ul>
            </div>
          )}

          <div className="flex flex-wrap justify-end gap-2 pt-2 border-t border-[#eef3f0]">
            <Button variant="secondary" size="sm" onClick={() => setCleanOpen(false)}>
              Cancel
            </Button>
            <Button variant="secondary" size="sm" loading={cleaningBusy} onClick={() => runClean(true)}>
              Preview Impact
            </Button>
            <Button variant="emerald" size="sm" loading={cleaningBusy} onClick={() => runClean(false)}>
              Apply Cleaning
            </Button>
          </div>
        </div>
      </Modal>

      {/* Records Preview Modal */}
      <Modal
        open={previewOpen}
        onClose={() => setPreviewOpen(false)}
        title={`Data Preview — ${previewData?.sheet_name || ""}`}
        subtitle={`${previewData?.total || 0} total rows preserved`}
        maxWidth="max-w-5xl"
      >
        <div className="space-y-3">
          <div className="flex gap-2">
            <Input
              placeholder="Search records..."
              value={previewSearch}
              onChange={(e) => setPreviewSearch(e.target.value)}
              className="h-9 max-w-xs"
            />
            <Button variant="secondary" size="sm" onClick={() => openPreview(previewSearch)}>
              <Search className="size-3.5" /> Search
            </Button>
          </div>
          {previewData && (
            <div className="overflow-x-auto rounded-xl border border-[#e5ece8]">
              <table className="w-full text-xs">
                <thead className="bg-[#f4f8f6] text-left text-[#42524b]">
                  <tr>
                    {previewData.columns.map((c) => (
                      <th key={c} className="px-3 py-2 font-semibold whitespace-nowrap">{c}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#eef3f0]">
                  {previewData.rows.map((r, i) => (
                    <tr key={i}>
                      {previewData.columns.map((c) => (
                        <td key={c} className="px-3 py-2 whitespace-nowrap text-[#334155]">
                          {String(r[c] ?? "—")}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
