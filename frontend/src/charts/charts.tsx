import type { ReactNode } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useId, useState } from "react";
import { Button } from "@/ui/primitives";

/** All charts share this frame: token colours, recessive grid, one y-axis, tooltip, and a data table for screen readers. */
export interface Series { key: string; name: string; color: string }
type Row = Record<string, string | number>;
const AXIS = { tick: { fill: "var(--muted)", fontSize: 12 }, tickLine: false, axisLine: false } as const;

function Tip({ active, payload, label, format }: { active?: boolean; label?: ReactNode; payload?: readonly { name?: unknown; value?: unknown; color?: string }[]; format: (n: number) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="glass rounded-tag px-3 py-2 text-caption">
      <p className="mb-1 text-muted">{label}</p>
      {payload.map((p) => <p key={String(p.name)} className="flex items-center gap-2"><span className="size-2 rounded-[2px]" style={{ background: p.color }} aria-hidden /><span className="text-muted">{String(p.name)}</span><span className="num ml-auto pl-3 font-medium text-ink">{format(Number(p.value))}</span></p>)}
    </div>
  );
}

function Frame({ label, data, x, series, format, children, height }: { label: string; data: Row[]; x: string; series: Series[]; format: (n: number) => string; children: ReactNode; height: number }) {
  const [table, setTable] = useState(false);
  return (
    <figure className="min-w-0">
      {table ? (
        <div className="overflow-auto" style={{ height }} tabIndex={0} role="region" aria-label={`${label}, data table`}>
          <table className="num w-full text-left text-meta">
            <thead className="sticky top-0 bg-surface text-muted"><tr><th className="py-1.5 font-medium">Period</th>{series.map((s) => <th key={s.key} className="py-1.5 text-right font-medium">{s.name}</th>)}</tr></thead>
            <tbody>{data.map((d, i) => <tr key={i} className="border-t border-line"><td className="py-1.5">{d[x]}</td>{series.map((s) => <td key={s.key} className="py-1.5 text-right">{format(Number(d[s.key] ?? 0))}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : <div role="img" aria-label={label} style={{ height }}><ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer></div>}
      <figcaption className="mt-2 flex justify-end"><Button variant="ghost" size="sm" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show as table"}</Button></figcaption>
    </figure>
  );
}
interface ChartProps { data: Row[]; x: string; series: Series[]; label: string; format?: (n: number) => string; axisFormat?: (n: number) => string; height?: number }
const plain = (n: number) => n.toLocaleString("en-IN");
const legend = (many: boolean) => many && <Legend itemSorter={null} verticalAlign="top" align="right" iconType="square" iconSize={8} height={28} formatter={(v) => <span style={{ color: "var(--muted)", fontSize: 12 }}>{v}</span>} />;

export function TrendChart({ data, x, series, label, format = plain, axisFormat = format, height = 280 }: ChartProps) {
  const id = useId();
  return (
    <Frame {...{ label, data, x, series, format, height }}>
      <AreaChart data={data} margin={{ top: 8, right: 4, left: 0, bottom: 0 }} accessibilityLayer={false}>
        <defs>{series.map((s) => <linearGradient key={s.key} id={`${id}${s.key}`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={s.color} stopOpacity={0.38} /><stop offset="1" stopColor={s.color} stopOpacity={0} /></linearGradient>)}</defs>
        <CartesianGrid vertical={false} stroke="var(--line)" />
        <XAxis dataKey={x} {...AXIS} minTickGap={28} />
        <YAxis {...AXIS} width={56} tickFormatter={axisFormat} allowDecimals={false} />
        <Tooltip content={(p) => <Tip {...p} format={format} />} cursor={{ stroke: "var(--control)" }} />
        {legend(series.length > 1)}
        {series.map((s) => <Area key={s.key} type="monotone" dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={2.5} fill={`url(#${id}${s.key})`} fillOpacity={1} isAnimationActive={false} activeDot={{ r: 4, stroke: "var(--surface)", strokeWidth: 2 }} />)}
      </AreaChart>
    </Frame>
  );
}

export function Columns({ data, x, series, label, format = plain, height = 240, stacked, colorOf }: ChartProps & { stacked?: boolean; colorOf?: (row: Row) => string }) {
  return (
    <Frame {...{ label, data, x, series, format, height }}>
      <BarChart data={data} margin={{ top: 8, right: 4, left: 0, bottom: 0 }} barCategoryGap="22%" accessibilityLayer={false}>
        <CartesianGrid vertical={false} stroke="var(--line)" />
        <XAxis dataKey={x} {...AXIS} minTickGap={12} />
        <YAxis {...AXIS} width={44} allowDecimals={false} />
        <Tooltip content={(p) => <Tip {...p} format={format} />} cursor={{ fill: "var(--elevated)" }} />
        {legend(series.length > 1)}
        {series.map((s, i) => (
          <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} stackId={stacked ? "a" : undefined} maxBarSize={36} isAnimationActive={false} stroke="var(--surface)" strokeWidth={stacked ? 1 : 0} radius={!stacked || i === series.length - 1 ? [4, 4, 0, 0] : 0}>
            {colorOf && data.map((d, n) => <Cell key={n} fill={colorOf(d)} />)}
          </Bar>
        ))}
      </BarChart>
    </Frame>
  );
}

/** Shape of a series beside its headline number. The full chart and its table are on the same page. */
export function Sparkline({ values, color = "var(--accent)" }: { values: number[]; color?: string }) {
  const id = useId();
  if (values.length < 2) return null;
  const max = Math.max(1, ...values);
  const points = values.map((v, i) => `${((i / (values.length - 1)) * 100).toFixed(1)},${(30 - (v / max) * 26).toFixed(1)}`).join(" ");
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" className="h-10 w-full" aria-hidden>
      <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={color} stopOpacity="0.35" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
      <polygon points={`0,32 ${points} 100,32`} fill={`url(#${id})`} />
      <polyline points={points} fill="none" stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

/** Ranked bars with the label and value written out: readable without a tooltip. */
export function RankedBars({ rows, format = plain }: { rows: { key: string; label: ReactNode; value: number; color?: string; note?: string }[]; format?: (n: number) => string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul className="space-y-3.5">
      {rows.map((r) => (
        <li key={r.key}>
          <div className="mb-1.5 flex items-baseline justify-between gap-3 text-meta"><span className="min-w-0 truncate">{r.label}</span><span className="num shrink-0 font-medium">{format(r.value)}{r.note && <span className="ml-1.5 font-normal text-muted">{r.note}</span>}</span></div>
          <div className="h-2 rounded-full bg-elevated" aria-hidden><div className="h-full rounded-full" style={{ width: `${(r.value / max) * 100}%`, background: `linear-gradient(90deg, color-mix(in srgb, ${r.color ?? "var(--accent)"} 45%, var(--elevated)), ${r.color ?? "var(--accent)"})` }} /></div>
        </li>
      ))}
    </ul>
  );
}
