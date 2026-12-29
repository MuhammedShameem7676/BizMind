"use client";

import React, { useState } from "react";
import { FileDown, FileSpreadsheet, FileText } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiDownload } from "@/lib/api";
import { Button, Card, Input } from "@/components/ui";

const ALL_SECTIONS = [
  { key: "overview", label: "Executive KPI Summary" },
  { key: "sales", label: "Sales Trends & Top Products" },
  { key: "finance", label: "Financial Performance (P&L)" },
  { key: "forecast", label: "30-Day ML Forecast" },
  { key: "customers", label: "Customer RFM Segments" },
  { key: "inventory", label: "Inventory & Resource Status" },
  { key: "anomalies", label: "Statistical Anomalies" },
  { key: "insights", label: "Grounded Recommendations" },
];

export default function ReportsPage() {
  const { activeBusiness, toast } = useApp();
  const [selected, setSelected] = useState<string[]>(ALL_SECTIONS.map((s) => s.key));
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [dlPdf, setDlPdf] = useState(false);
  const [dlXlsx, setDlXlsx] = useState(false);

  function toggle(key: string) {
    setSelected((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  }

  async function download(kind: "pdf" | "excel") {
    if (!activeBusiness) return;
    if (selected.length === 0) {
      toast("Select at least one report section.", "error");
      return;
    }
    const qs = new URLSearchParams({ sections: selected.join(",") });
    if (startDate) qs.set("start_date", startDate);
    if (endDate) qs.set("end_date", endDate);
    const ext = kind === "pdf" ? "pdf" : "xlsx";
    const fname = `BizMind_${activeBusiness.name.replace(/\s+/g, "_")}_Report.${ext}`;
    if (kind === "pdf") setDlPdf(true);
    else setDlXlsx(true);
    try {
      await apiDownload(`/businesses/${activeBusiness.id}/reports/${kind}?${qs.toString()}`, fname);
      toast(`Downloaded ${fname}`, "success");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Download failed", "error");
    } finally {
      setDlPdf(false);
      setDlXlsx(false);
    }
  }

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e]">
          Executive Reports Export
        </h1>
        <p className="text-sm text-[#5f6f68] mt-0.5">
          Generate downloadable PDF and multi-sheet Excel reports directly from verified calculations
        </p>
      </div>

      <Card className="p-6 space-y-5">
        <div>
          <h2 className="text-sm font-semibold text-[#18221e] mb-3">1. Choose Report Sections</h2>
          <div className="grid sm:grid-cols-2 gap-2.5">
            {ALL_SECTIONS.map((s) => {
              const checked = selected.includes(s.key);
              return (
                <label
                  key={s.key}
                  className={`flex items-center gap-3 rounded-xl border px-3.5 py-2.5 text-sm cursor-pointer transition ${
                    checked
                      ? "border-[#10b981] bg-[#ecfdf5]/60 text-[#0f3d2e] font-medium"
                      : "border-[#e5ece8] bg-white text-[#54655e]"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggle(s.key)}
                    className="accent-[#0f3d2e] size-4"
                  />
                  {s.label}
                </label>
              );
            })}
          </div>
        </div>

        <div>
          <h2 className="text-sm font-semibold text-[#18221e] mb-2">2. Optional Date Range Filter</h2>
          <div className="flex flex-wrap items-center gap-3">
            <Input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="w-44 h-9 text-xs" />
            <span className="text-xs text-[#6e7f78]">to</span>
            <Input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="w-44 h-9 text-xs" />
          </div>
        </div>

        <div className="flex flex-wrap gap-3 pt-3 border-t border-[#eef3f0]">
          <Button size="lg" loading={dlPdf} onClick={() => download("pdf")}>
            <FileText className="size-4" /> Download PDF Report
          </Button>
          <Button size="lg" variant="emerald" loading={dlXlsx} onClick={() => download("excel")}>
            <FileSpreadsheet className="size-4" /> Download Excel Workbook
          </Button>
        </div>

        <p className="text-[11px] text-[#7c8e86] flex items-center gap-1.5">
          <FileDown className="size-3.5" /> Reports for synthetic demo businesses are clearly watermarked as synthetic sample data.
        </p>
      </Card>
    </div>
  );
}
