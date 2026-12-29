"use client";

import React from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  Treemap,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { formatCurrency, formatNumber } from "@/lib/format";

const PALETTE = ["#0f3d2e", "#10b981", "#065f46", "#34d399", "#165642", "#6ee7b7", "#1e293b", "#475569"];

// Custom clean treemap cell
function TreemapCell(props: {
  x?: number;
  y?: number;
  width?: number;
  height?: number;
  name?: string;
  index?: number;
  onSelect?: (name: string) => void;
}) {
  const { x = 0, y = 0, width = 0, height = 0, name = "", index = 0, onSelect } = props;
  if (width <= 6 || height <= 6) return null;
  const fill = PALETTE[index % PALETTE.length];
  return (
    <g
      className={onSelect ? "cursor-pointer" : undefined}
      onClick={() => onSelect && name && onSelect(name)}
    >
      <rect
        x={x + 1.5}
        y={y + 1.5}
        width={Math.max(0, width - 3)}
        height={Math.max(0, height - 3)}
        rx={8}
        fill={fill}
        stroke="#ffffff"
        strokeWidth={1.5}
      />
      {width > 64 && height > 34 && (
        <text
          x={x + 10}
          y={y + 22}
          fill={index % PALETTE.length === 5 ? "#0f3d2e" : "#ffffff"}
          fontSize={11}
          fontWeight={600}
        >
          {name.length > Math.floor(width / 7.5) ? name.slice(0, Math.floor(width / 7.5) - 1) + "…" : name}
        </text>
      )}
    </g>
  );
}

export function WaterfallChartView({
  data,
  currency,
}: {
  data: Array<{ step: string; base: number; value: number; display: number; type: string }>;
  currency: string;
}) {
  if (!data.length) return null;
  const colorFor = (type: string) => {
    if (type === "total" || type === "subtotal") return "#0f3d2e";
    if (type === "negative") return "#f59e0b";
    if (type === "final_pos") return "#10b981";
    return "#dc2626";
  };

  return (
    <div className="h-[290px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 10, right: 12, left: 12, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
          <XAxis dataKey="step" tick={{ fontSize: 11, fill: "#334155" }} tickLine={false} axisLine={false} />
          <YAxis
            tick={{ fontSize: 11, fill: "#64756e" }}
            tickLine={false}
            axisLine={false}
            tickFormatter={(v) => formatCurrency(v, currency, true)}
          />
          <Tooltip
            formatter={(_val: unknown, _name: unknown, item: { payload?: { display?: number } }) => [
              formatCurrency(item?.payload?.display ?? 0, currency),
              "Amount",
            ]}
            contentStyle={{ borderRadius: 12, border: "1px solid #e5ece8", fontSize: 12 }}
          />
          <Bar dataKey="base" stackId="wf" fill="transparent" isAnimationActive={false} />
          <Bar dataKey="value" stackId="wf" radius={[6, 6, 0, 0]}>
            {data.map((entry, idx) => (
              <Cell key={idx} fill={colorFor(entry.type)} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function TreemapChartView({
  data,
  currency,
  onSelect,
}: {
  data: Array<{ name: string; value: number; share_pct: number }>;
  currency: string;
  onSelect?: (name: string) => void;
}) {
  if (!data.length) return null;
  return (
    <div className="h-[300px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <Treemap
          data={data}
          dataKey="value"
          nameKey="name"
          stroke="#fff"
          content={<TreemapCell onSelect={onSelect} />}
        >
          <Tooltip
            formatter={(val: unknown, _n: unknown, item: { payload?: { name?: string; share_pct?: number } }) => [
              `${formatCurrency(Number(val), currency)} (${item?.payload?.share_pct ?? 0}%)`,
              item?.payload?.name || "Share",
            ]}
            contentStyle={{ borderRadius: 12, border: "1px solid #e5ece8", fontSize: 12 }}
          />
        </Treemap>
      </ResponsiveContainer>
    </div>
  );
}

export function ParetoChartView({
  data,
  currency,
  onSelectProduct,
}: {
  data: Array<{ product: string; revenue: number; cumulative_pct: number }>;
  currency: string;
  onSelectProduct?: (product: string) => void;
}) {
  return (
    <div className="h-[310px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 10, right: 16, left: 12, bottom: 28 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" vertical={false} />
          <XAxis
            dataKey="product"
            tick={{ fontSize: 9.5, fill: "#475569" }}
            interval={0}
            angle={-25}
            textAnchor="end"
            height={52}
            tickFormatter={(v: string) => (v.length > 15 ? v.slice(0, 14) + "…" : v)}
          />
          <YAxis
            yAxisId="left"
            tick={{ fontSize: 11, fill: "#64756e" }}
            tickFormatter={(v) => formatCurrency(v, currency, true)}
          />
          <YAxis
            yAxisId="right"
            orientation="right"
            domain={[0, 100]}
            tick={{ fontSize: 11, fill: "#10b981" }}
            tickFormatter={(v) => `${v}%`}
          />
          <Tooltip
            formatter={(val: unknown, name: unknown) =>
              name === "cumulative_pct"
                ? [`${val}%`, "Cumulative Share"]
                : [formatCurrency(Number(val), currency), "Revenue"]
            }
            contentStyle={{ borderRadius: 12, border: "1px solid #e5ece8", fontSize: 12 }}
          />
          <Bar
            yAxisId="left"
            dataKey="revenue"
            fill="#0f3d2e"
            radius={[6, 6, 0, 0]}
            className={onSelectProduct ? "cursor-pointer" : undefined}
            onClick={(entry: { product?: string }) => {
              if (onSelectProduct && entry?.product) onSelectProduct(entry.product);
            }}
          />
          <Line yAxisId="right" type="monotone" dataKey="cumulative_pct" stroke="#10b981" strokeWidth={2.5} dot={{ r: 3 }} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

export function PriceVolumeBubbleView({
  data,
  currency,
  onSelectProduct,
}: {
  data: Array<{ product: string; avg_price: number; quantity: number; revenue: number; profit?: number | null }>;
  currency: string;
  onSelectProduct?: (product: string) => void;
}) {
  return (
    <div className="h-[310px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ScatterChart margin={{ top: 12, right: 16, left: 12, bottom: 10 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#eef3f0" />
          <XAxis
            type="number"
            dataKey="avg_price"
            name="Avg Price"
            tick={{ fontSize: 11, fill: "#64756e" }}
            tickFormatter={(v) => formatCurrency(v, currency, true)}
          />
          <YAxis
            type="number"
            dataKey="quantity"
            name="Units Sold"
            tick={{ fontSize: 11, fill: "#64756e" }}
          />
          <ZAxis type="number" dataKey="revenue" range={[60, 720]} name="Revenue" />
          <Tooltip
            cursor={{ strokeDasharray: "3 3" }}
            content={({ payload }) => {
              const p = payload?.[0]?.payload as { product: string; avg_price: number; quantity: number; revenue: number; profit?: number | null } | undefined;
              if (!p) return null;
              return (
                <div className="rounded-xl border border-[#e5ece8] bg-white px-3 py-2 text-xs shadow-lg">
                  <p className="font-semibold text-[#0f3d2e]">{p.product}</p>
                  <p className="text-[#54655e] mt-1">Avg Price: <strong>{formatCurrency(p.avg_price, currency)}</strong></p>
                  <p className="text-[#54655e]">Volume: <strong>{formatNumber(p.quantity)}</strong> units</p>
                  <p className="text-[#047857]">Revenue: <strong>{formatCurrency(p.revenue, currency)}</strong></p>
                  {p.profit !== null && p.profit !== undefined && (
                    <p className="text-[#0f3d2e]">Profit: <strong>{formatCurrency(p.profit, currency)}</strong></p>
                  )}
                </div>
              );
            }}
          />
          <Scatter
            data={data}
            fill="#10b981"
            fillOpacity={0.78}
            stroke="#0f3d2e"
            strokeWidth={1}
            className={onSelectProduct ? "cursor-pointer" : undefined}
            onClick={(pt: { product?: string }) => {
              if (onSelectProduct && pt?.product) onSelectProduct(pt.product);
            }}
          />
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}

export function ActivityHeatmapView({
  heatmap,
  weekdaySummary,
  currency,
}: {
  heatmap: Array<{ week: string; day: string; day_idx: number; revenue: number }>;
  weekdaySummary: Array<{ day: string; avg_revenue: number }>;
  currency: string;
}) {
  const weeks = Array.from(new Set(heatmap.map((h) => h.week)));
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const maxVal = Math.max(...heatmap.map((h) => h.revenue), 1);

  const cellColor = (val: number) => {
    if (val <= 0) return "#f1f5f3";
    const ratio = val / maxVal;
    if (ratio > 0.78) return "#0f3d2e";
    if (ratio > 0.55) return "#047857";
    if (ratio > 0.32) return "#10b981";
    if (ratio > 0.14) return "#6ee7b7";
    return "#d1fae5";
  };

  return (
    <div className="grid lg:grid-cols-12 gap-6 items-center">
      <div className="lg:col-span-8 overflow-x-auto">
        <div className="min-w-[420px]">
          <div className="grid grid-cols-[64px_repeat(7,1fr)] gap-1.5 mb-1.5">
            <div />
            {days.map((d) => (
              <div key={d} className="text-center text-[10px] font-semibold uppercase tracking-wider text-[#6e7f78]">
                {d}
              </div>
            ))}
          </div>
          <div className="space-y-1.5">
            {weeks.map((w) => (
              <div key={w} className="grid grid-cols-[64px_repeat(7,1fr)] gap-1.5 items-center">
                <span className="text-[10px] text-[#6e7f78] font-mono">{w}</span>
                {days.map((d) => {
                  const pt = heatmap.find((h) => h.week === w && h.day === d);
                  const val = pt?.revenue || 0;
                  return (
                    <div
                      key={d}
                      title={`${w} · ${d}: ${formatCurrency(val, currency)}`}
                      className="h-7 rounded-md transition-transform hover:scale-105 cursor-pointer"
                      style={{ backgroundColor: cellColor(val) }}
                    />
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="lg:col-span-4">
        <p className="text-xs font-semibold text-[#18221e] mb-2">Avg Daily Revenue by Weekday</p>
        <div className="h-[220px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={weekdaySummary} layout="vertical" margin={{ left: 0, right: 12 }}>
              <XAxis type="number" hide />
              <YAxis type="category" dataKey="day" width={36} tick={{ fontSize: 11, fill: "#475569" }} axisLine={false} tickLine={false} />
              <Tooltip formatter={(v: unknown) => formatCurrency(Number(v), currency)} />
              <Bar dataKey="avg_revenue" fill="#0f3d2e" radius={[0, 6, 6, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}

export function SparklineMini({ data }: { data: Array<{ v: number }> }) {
  if (!data || data.length < 2) return null;
  return (
    <div className="h-9 w-24">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data}>
          <Area type="monotone" dataKey="v" stroke="#10b981" strokeWidth={1.8} fill="#10b981" fillOpacity={0.14} dot={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
