"use client";

import { Table2 } from "lucide-react";
import * as React from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Card, cn } from "@/components/ui";
import { count, inr, monthLabel } from "@/lib/format";

export const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)"];
const AXIS = { stroke: "var(--chart-ink)", fontSize: 11, tickLine: false, axisLine: false } as const;

/* ---------------- Card wrapper with insight + table view ---------------- */
export function ChartCard({ title, insight, children, table, action, className }: {
  title: string; insight?: React.ReactNode; children: React.ReactNode; className?: string; action?: React.ReactNode;
  table?: { headers: string[]; rows: (string | number)[][] };
}) {
  const [showTable, setShowTable] = React.useState(false);
  return (
    <Card className={cn("flex flex-col", className)}>
      <div className="flex items-start justify-between gap-3 px-4 pt-3.5">
        <div>
          <h3 className="text-[14.5px] font-semibold">{title}</h3>
          {insight && <p className="mt-0.5 text-[13px] text-muted-foreground">{insight}</p>}
        </div>
        <div className="flex items-center gap-1">
          {action}
          {table && (
            <button onClick={() => setShowTable((s) => !s)} className={cn("rounded-md p-1.5 text-muted-foreground hover:bg-muted", showTable && "bg-muted text-foreground")}
              aria-pressed={showTable} aria-label={showTable ? "Show chart" : "Show as table"} title={showTable ? "Show chart" : "Show as table"}>
              <Table2 className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
      <div className="flex-1 px-4 pb-4 pt-3">
        {showTable && table ? (
          <div className="max-h-[320px] overflow-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-muted-foreground"><tr>{table.headers.map((h) => <th key={h} className="py-1 pr-3 font-medium">{h}</th>)}</tr></thead>
              <tbody>{table.rows.map((r, i) => <tr key={i} className="border-t">{r.map((c, j) => <td key={j} className={cn("py-1.5 pr-3", j > 0 && "num")}>{c}</td>)}</tr>)}</tbody>
            </table>
          </div>
        ) : children}
      </div>
    </Card>
  );
}

export function NoData({ text = "No data for this selection." }: { text?: string }) {
  return <div className="flex h-[180px] items-center justify-center rounded-md border border-dashed text-sm text-muted-foreground">{text}</div>;
}

/* ---------------- KPI tile ---------------- */
export function Kpi({ label, value, sub, footnote, tone }: { label: string; value: React.ReactNode; sub?: React.ReactNode; footnote?: React.ReactNode; tone?: "default" | "muted" }) {
  return (
    <Card className="p-4">
      <div className="label">{label}</div>
      <div className={cn("mt-1.5 text-[22px] font-semibold leading-tight num", tone === "muted" && "text-muted-foreground")}>{value}</div>
      {sub && <div className="mt-1 text-[13px] text-muted-foreground num">{sub}</div>}
      {footnote && <div className="mt-2 border-t pt-2 text-[11.5px] text-muted-foreground">{footnote}</div>}
    </Card>
  );
}

/* ---------------- Horizontal bar list (HTML; best for long labels) ---------------- */
export function BarList({ items, valueFormat = inr, href, max = 10, secondary }: {
  items: { label: string; value: number; key?: string | number; sub?: string }[];
  valueFormat?: (v: number) => string; href?: (item: any) => string | undefined; max?: number; secondary?: (item: any) => string;
}) {
  if (!items.length) return <NoData />;
  const shown = items.slice(0, max);
  const top = Math.max(...shown.map((i) => i.value), 1);
  return (
    <ul className="space-y-2.5">
      {shown.map((it, i) => {
        const link = href?.(it);
        const label = link ? <a href={link} className="hover:text-accent hover:underline">{it.label}</a> : it.label;
        return (
          <li key={it.key ?? i} className="group" title={`${it.label}: ${valueFormat(it.value)}${it.sub ? ` · ${it.sub}` : ""}`}>
            <div className="mb-1 flex items-baseline justify-between gap-3 text-[13px]">
              <span className="min-w-0 truncate">{label}</span>
              <span className="shrink-0 font-medium num">{valueFormat(it.value)}{secondary && <span className="ml-1.5 font-normal text-muted-foreground">{secondary(it)}</span>}</span>
            </div>
            <div className="h-2 rounded-full bg-muted">
              <div className="h-2 rounded-full transition-opacity group-hover:opacity-80" style={{ width: `${Math.max((it.value / top) * 100, 1.5)}%`, background: "var(--series-1)" }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/* ---------------- Tooltip ---------------- */
function TipBox({ active, payload, label, fmt, labelFmt }: any) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border bg-card px-3 py-2 text-xs shadow-lg">
      <div className="mb-1 font-medium">{labelFmt ? labelFmt(label) : label}</div>
      {payload.map((p: any) => (
        <div key={p.dataKey} className="flex items-center gap-2 num">
          <span className="h-2 w-2 rounded-full" style={{ background: p.color || p.payload?.fill }} />
          <span className="text-muted-foreground">{p.name}</span>
          <span className="ml-auto pl-3 font-medium">{fmt ? fmt(p.value, p.dataKey) : p.value}</span>
        </div>
      ))}
    </div>
  );
}

/* ---------------- Monthly trend: one measure at a time (no dual axis) ---------------- */
export function TrendChart({ data, height = 220 }: { data: { month: string; count: number; value: number }[]; height?: number }) {
  const [metric, setMetric] = React.useState<"count" | "value">("count");
  if (!data.length) return <NoData />;
  return (
    <div>
      <div className="mb-2 inline-flex rounded-md border p-0.5 text-xs" role="group" aria-label="Measure">
        {(["count", "value"] as const).map((m) => (
          <button key={m} onClick={() => setMetric(m)} className={cn("rounded px-2.5 py-1", metric === m ? "bg-muted font-medium" : "text-muted-foreground")} aria-pressed={metric === m}>
            {m === "count" ? "Tenders" : "Value"}
          </button>
        ))}
      </div>
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={data} margin={{ top: 6, right: 8, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id="trendFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--series-1)" stopOpacity={0.22} />
              <stop offset="100%" stopColor="var(--series-1)" stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
          <XAxis dataKey="month" tickFormatter={monthLabel} {...AXIS} minTickGap={18} />
          <YAxis {...AXIS} width={metric === "value" ? 64 : 40} tickFormatter={(v) => (metric === "value" ? inr(v) : count(v))} />
          <Tooltip content={<TipBox labelFmt={monthLabel} fmt={(v: number) => (metric === "value" ? inr(v) : count(v))} />} cursor={{ stroke: "var(--chart-ink)", strokeDasharray: "3 3" }} />
          <Area type="monotone" dataKey={metric} name={metric === "count" ? "Tenders" : "Value"} stroke="var(--series-1)" strokeWidth={2} fill="url(#trendFill)" activeDot={{ r: 4, strokeWidth: 2, stroke: "hsl(var(--card))" }} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

/* ---------------- Donut with direct-labelled legend ---------------- */
export function Donut({ items, valueFormat = count, centerLabel }: { items: { label: string; value: number }[]; valueFormat?: (v: number) => string; centerLabel?: string }) {
  const total = items.reduce((s, i) => s + i.value, 0);
  if (!total) return <NoData />;
  const data = items.slice(0, 4);
  if (items.length > 4) data.push({ label: "Other", value: items.slice(4).reduce((s, i) => s + i.value, 0) });
  const color = (i: number, label: string) => (label === "Other" ? "var(--series-other)" : SERIES[i]);
  return (
    <div className="flex flex-col items-center gap-4 sm:flex-row">
      <div className="relative h-[170px] w-[170px] shrink-0">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="label" innerRadius={52} outerRadius={80} paddingAngle={2} stroke="hsl(var(--card))" strokeWidth={2} isAnimationActive={false}>
              {data.map((d, i) => <Cell key={d.label} fill={color(i, d.label)} />)}
            </Pie>
            <Tooltip content={<TipBox fmt={(v: number) => `${valueFormat(v)} (${((v / total) * 100).toFixed(1)}%)`} />} />
          </PieChart>
        </ResponsiveContainer>
        {centerLabel && (
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
            <span className="text-[15px] font-semibold num">{valueFormat(total)}</span>
            <span className="text-[11px] text-muted-foreground">{centerLabel}</span>
          </div>
        )}
      </div>
      <ul className="w-full space-y-1.5 text-[13px]">
        {data.map((d, i) => (
          <li key={d.label} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: color(i, d.label) }} aria-hidden />
            <span className="min-w-0 flex-1 truncate">{d.label}</span>
            <span className="font-medium num">{valueFormat(d.value)}</span>
            <span className="w-12 text-right text-muted-foreground num">{((d.value / total) * 100).toFixed(1)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ---------------- Stacked bars (e.g. won / lost / pending per year) ---------------- */
export function StackedBars({ data, xKey, series, height = 220, xFormat }: {
  data: Record<string, any>[]; xKey: string; series: { key: string; label: string }[]; height?: number; xFormat?: (v: any) => string;
}) {
  if (!data.length) return <NoData />;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 6, right: 8, left: 0, bottom: 0 }} barCategoryGap="28%">
        <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
        <XAxis dataKey={xKey} {...AXIS} tickFormatter={xFormat} />
        <YAxis {...AXIS} width={36} allowDecimals={false} />
        <Tooltip content={<TipBox labelFmt={xFormat} />} cursor={{ fill: "var(--chart-grid)", opacity: 0.5 }} />
        <Legend iconType="square" iconSize={9} wrapperStyle={{ fontSize: 12, color: "var(--chart-ink)" }} />
        {series.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.label} stackId="a" fill={SERIES[i]} stroke="hsl(var(--card))" strokeWidth={1}
            radius={i === series.length - 1 ? [4, 4, 0, 0] : [0, 0, 0, 0]} maxBarSize={42} />
        ))}
      </BarChart>
    </ResponsiveContainer>
  );
}

/* ---------------- Vertical single-series bars ---------------- */
export function SimpleBars({ data, xKey, yKey, label, height = 220, yFormat = count }: {
  data: Record<string, any>[]; xKey: string; yKey: string; label: string; height?: number; yFormat?: (v: number) => string;
}) {
  if (!data.length) return <NoData />;
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 6, right: 8, left: 0, bottom: 0 }} barCategoryGap="30%">
        <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
        <XAxis dataKey={xKey} {...AXIS} interval={0} fontSize={10.5} />
        <YAxis {...AXIS} width={44} tickFormatter={yFormat} />
        <Tooltip content={<TipBox fmt={(v: number) => yFormat(v)} />} cursor={{ fill: "var(--chart-grid)", opacity: 0.5 }} />
        <Bar dataKey={yKey} name={label} fill="var(--series-1)" radius={[4, 4, 0, 0]} maxBarSize={40} />
      </BarChart>
    </ResponsiveContainer>
  );
}

/* ---------------- India hex-tile map (original layout, sequential blue) ---------------- */
const TILES: Record<string, [number, number, string]> = {
  "Ladakh": [3, 0, "LA"], "Jammu and Kashmir": [2, 1, "JK"], "Himachal Pradesh": [3, 2, "HP"], "Punjab": [2, 2, "PB"], "Chandigarh": [2, 3, "CH"],
  "Uttarakhand": [4, 3, "UK"], "Haryana": [3, 3, "HR"], "Delhi": [3, 4, "DL"], "Rajasthan": [1, 4, "RJ"], "Uttar Pradesh": [4, 4, "UP"],
  "Bihar": [6, 4, "BR"], "Sikkim": [7, 3, "SK"], "Arunachal Pradesh": [10, 3, "AR"], "Assam": [9, 4, "AS"], "Nagaland": [10, 4, "NL"],
  "Meghalaya": [8, 4, "ML"], "Manipur": [10, 5, "MN"], "Mizoram": [9, 6, "MZ"], "Tripura": [8, 5, "TR"], "West Bengal": [7, 5, "WB"],
  "Jharkhand": [6, 5, "JH"], "Gujarat": [0, 5, "GJ"], "Madhya Pradesh": [3, 5, "MP"], "Chhattisgarh": [5, 6, "CG"], "Odisha": [6, 6, "OD"],
  "Dadra and Nagar Haveli and Daman and Diu": [0, 6, "DN"], "Maharashtra": [2, 6, "MH"], "Telangana": [4, 7, "TS"], "Goa": [1, 8, "GA"],
  "Karnataka": [2, 8, "KA"], "Andhra Pradesh": [4, 8, "AP"], "Kerala": [2, 9, "KL"], "Tamil Nadu": [3, 9, "TN"], "Puducherry": [4, 9, "PY"],
  "Lakshadweep": [0, 9, "LD"], "Andaman and Nicobar Islands": [8, 9, "AN"],
};

export function IndiaTileMap({ data, metric = "count", onSelect }: { data: { state: string; count: number; value?: number }[]; metric?: "count" | "value"; onSelect?: (state: string) => void }) {
  const [hover, setHover] = React.useState<string | null>(null);
  const byState = new Map(data.map((d) => [d.state, d]));
  const vals = data.map((d) => (metric === "value" ? d.value || 0 : d.count)).filter((v) => v > 0);
  const maxV = Math.max(...vals, 1);
  const step = (v: number) => (v <= 0 ? 0 : Math.min(7, 1 + Math.floor((Math.sqrt(v / maxV)) * 6.999)));
  const r = 19;
  const w = Math.sqrt(3) * r;
  const fmt = metric === "value" ? inr : count;
  const hov = hover ? byState.get(hover) : null;
  return (
    <div>
      <svg viewBox={`0 0 ${w * 11.6} ${r * 1.5 * 10 + r * 1.2}`} className="h-auto w-full max-w-[460px]" role="img" aria-label="Tenders by state">
        {Object.entries(TILES).map(([state, [c, row, code]]) => {
          const d = byState.get(state);
          const v = d ? (metric === "value" ? d.value || 0 : d.count) : 0;
          const s = step(v);
          const cx = w * c + (row % 2 ? w / 2 : 0) + w / 2 + 2;
          const cy = r * 1.5 * row + r + 2;
          const pts = Array.from({ length: 6 }, (_, k) => { const a = (Math.PI / 3) * k + Math.PI / 6; return `${cx + (r - 1.5) * Math.cos(a)},${cy + (r - 1.5) * Math.sin(a)}`; }).join(" ");
          return (
            <g key={state} onMouseEnter={() => setHover(state)} onMouseLeave={() => setHover(null)} onClick={() => onSelect?.(state)} className={onSelect ? "cursor-pointer" : undefined}>
              <title>{`${state}: ${fmt(v)}`}</title>
              <polygon points={pts} fill={`var(--seq-${s})`} stroke={hover === state ? "hsl(var(--foreground))" : "hsl(var(--card))"} strokeWidth={hover === state ? 2 : 2} />
              <text x={cx} y={cy + 3.5} textAnchor="middle" fontSize="9.5" fontWeight={600} fill={s >= 4 ? "#fff" : "var(--chart-ink)"} pointerEvents="none">{code}</text>
            </g>
          );
        })}
      </svg>
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <span className="min-h-[18px]">{hov || hover ? <><span className="font-medium text-foreground">{hover}</span>: {fmt(hov ? (metric === "value" ? hov.value || 0 : hov.count) : 0)}</> : "Hover a state"}</span>
        <span className="flex items-center gap-1">Less {[1, 2, 3, 4, 5, 6, 7].map((s) => <span key={s} className="h-2.5 w-4 rounded-sm" style={{ background: `var(--seq-${s})` }} />)} More</span>
      </div>
    </div>
  );
}

export function WinLossBar({ won, lost, pending }: { won: number; lost: number; pending: number }) {
  const total = won + lost + pending || 1;
  return (
    <div className="flex items-center gap-2" title={`Won ${won} · Lost ${lost} · Pending/rejected ${pending}`}>
      <div className="flex h-2 w-28 overflow-hidden rounded-full bg-muted">
        <span style={{ width: `${(won / total) * 100}%`, background: "var(--series-1)" }} />
        <span style={{ width: `${(lost / total) * 100}%`, background: "var(--series-2)", borderLeft: won ? "2px solid hsl(var(--card))" : undefined }} />
        <span style={{ width: `${(pending / total) * 100}%`, background: "var(--series-other)", borderLeft: won + lost ? "2px solid hsl(var(--card))" : undefined }} />
      </div>
      <span className="text-xs text-muted-foreground num">{won} · {lost} · {pending}</span>
    </div>
  );
}
