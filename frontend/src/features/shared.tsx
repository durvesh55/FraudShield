import { FlaskConical } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/app/auth";
import { api, download } from "@/lib/api";
import { dateTime, dateTimeFull, label, percent, relative } from "@/lib/format";
import { RANGES, useAction, useAssignees, useRange } from "@/lib/hooks";
import type { Assessment, AuthEvent, Confusion } from "@/lib/types";
import { useToast } from "@/ui/overlays";
import { Badge, Button, cx, LEVEL_VAR, Mono, Select, SeverityBadge, SimulatedTag, StatusPill, Tip } from "@/ui/primitives";

/**
 * The signature view of the product: a score drawn as the sum of its parts on a 100-point track.
 * Segment widths are points, so the filled length is the score itself; ticks mark the level boundaries.
 */
export function ScoreComposition({ a, compact }: { a: Assessment; compact?: boolean }) {
  const [focus, setFocus] = useState<string | null>(null);
  const parts = a.factors.filter((f) => f.contribution > 0).sort((x, y) => y.contribution - x.contribution);
  const quiet = a.factors.filter((f) => f.contribution === 0);
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="num text-[2.5rem] leading-none font-semibold tracking-tight">{a.score}<span className="ml-1 text-section font-normal text-muted">/ 100</span></p>
        <SeverityBadge level={a.level} />
      </div>
      <div className="relative mt-5 mb-7">
        <div className="flex h-3 gap-0.5 overflow-hidden rounded-full bg-elevated" role="img" aria-label={parts.length ? `Score ${a.score} of 100: ${parts.map((p) => `${p.label} ${p.contribution}`).join(", ")}` : "Score 0 of 100"}>
          {parts.map((p) => <span key={p.factor} onMouseEnter={() => setFocus(p.factor)} onMouseLeave={() => setFocus(null)} className="h-full transition-opacity" style={{ width: `calc(${p.contribution}% - 2px)`, background: LEVEL_VAR[a.level], opacity: focus && focus !== p.factor ? 0.3 : 1 }} />)}
        </div>
        {([[30, "Medium"], [60, "High"], [80, "Critical"]] as const).map(([at, name]) => (
          <span key={at} aria-hidden className="absolute top-0 h-4.5 border-l border-muted/60 pl-1.5 text-[0.6875rem] leading-none text-muted" style={{ left: `${at}%` }}><span className="relative top-4 -left-1.5 whitespace-nowrap">{at} {name}</span></span>
        ))}
      </div>
      {parts.length > 0 && (
        <ul className="divide-y divide-line">
          {parts.map((p) => {
            const hits = a.hits.filter((h) => h.factor === p.factor);
            return (
              <li key={p.factor} onMouseEnter={() => setFocus(p.factor)} onMouseLeave={() => setFocus(null)} className={cx("py-3 transition-opacity", focus && focus !== p.factor && "opacity-50")}>
                <div className="flex items-baseline justify-between gap-3"><span className="font-medium">{p.label}</span><span className="num shrink-0 text-muted"><span className="font-semibold text-ink">+{p.contribution}</span> of {p.weight}</span></div>
                {!compact && hits.map((h) => <p key={h.rule_code} className="mt-1 text-meta text-muted"><Mono className="mr-2 text-ink">{h.rule_code}</Mono>{h.explanation}{h.contribution === 0 && " (same signal as above, not counted twice)"}</p>)}
              </li>
            );
          })}
        </ul>
      )}
      {a.hits.length === 0 && <p className="text-muted">No detection rule fired for this event.</p>}
      {!compact && quiet.length > 0 && parts.length > 0 && <p className="mt-3 text-meta text-muted">No signal from: {quiet.map((f) => f.label.toLowerCase().replace("ip/", "IP/")).join(", ")}.</p>}
      {a.model_score !== null && (
        <div className="mt-4 flex items-center justify-between gap-4 rounded-control bg-elevated px-4 py-3">
          <div><p className="font-medium">Anomaly model</p><p className="text-meta text-muted">Shown for context. It does not change the risk score.</p></div>
          <p className="num shrink-0 text-right"><span className="font-semibold">{a.model_score.toFixed(2)}</span><span className="block text-caption text-muted">{a.model_score >= 0.5 ? "Unusual" : "Typical"}</span></p>
        </div>
      )}
    </div>
  );
}

export const Time = ({ iso, full, ago }: { iso: string; full?: boolean; ago?: boolean }) => <Tip content={dateTimeFull(iso)}><time dateTime={iso} className="num whitespace-nowrap" tabIndex={-1}>{ago ? relative(iso) : full ? dateTimeFull(iso) : dateTime(iso)}</time></Tip>;
export const Tags = ({ simulated }: { simulated: boolean }) => (simulated ? <SimulatedTag /> : null);
export const RuleCodes = ({ codes, max = 3 }: { codes: string[]; max?: number }) => (
  <span className="inline-flex flex-wrap gap-1">{codes.slice(0, max).map((c) => <Badge key={c}>{c}</Badge>)}{codes.length > max && <Tip content={codes.slice(max).join(", ")}><span tabIndex={0}><Badge>+{codes.length - max}</Badge></span></Tip>}</span>
);

export function RangeSelect({ range }: { range: ReturnType<typeof useRange> }) {
  return <Select className="w-40" aria-label="Date range" value={range.value} onChange={(e) => range.set(e.target.value)} options={RANGES} />;
}

export function AssigneeSelect({ kind, id, value, disabled }: { kind: "alerts" | "incidents"; id: string; value: string | null; disabled?: boolean }) {
  const { me, can } = useAuth();
  const people = useAssignees();
  const assign = useAction((assignee_id: string | null) => api.post(`/${kind}/${id}/assign`, { assignee_id }), { success: "Assignment updated" });
  if (!can(`${kind}:write`)) return null;
  return (
    <Select aria-label="Assigned to" placeholder="Unassigned" className="w-full" disabled={disabled || assign.isPending} value={value ?? ""} onChange={(e) => assign.mutate(e.target.value || null)}
      options={people.map((p) => ({ value: p.id, label: p.id === me.id ? `${p.full_name} (you)` : p.full_name }))} />
  );
}

export function DownloadButton({ path, params, children, variant, size, icon }: { path: string; params?: Record<string, string | string[] | undefined>; children: ReactNode; variant?: "primary" | "secondary" | "ghost"; size?: "sm" | "md"; icon?: ReactNode }) {
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  return <Button variant={variant} size={size} loading={busy} onClick={() => { setBusy(true); download(path, params).then(() => toast.success("Download started"), (e) => toast.error(e, "Download failed")).finally(() => setBusy(false)); }}>{!busy && icon}{children}</Button>;
}

export function AuthEventList({ events }: { events: AuthEvent[] }) {
  return (
    <ul className="divide-y divide-line">
      {events.map((e) => (
        <li key={e.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2.5">
          <div className="min-w-0"><p className="flex flex-wrap items-center gap-2"><span className="font-medium">{label(e.event_type)}</span><StatusPill status={e.outcome} /></p><p className="mt-0.5 text-meta text-muted"><Mono>{e.ip_address ?? "No IP"}</Mono>, {e.location_city ?? "location unknown"}</p></div>
          <span className="text-meta text-muted"><Time iso={e.occurred_at} /></span>
        </li>
      ))}
    </ul>
  );
}

export function Metrics({ m }: { m: Partial<Confusion> }) {
  const items: [string, number | null | undefined, string][] = [
    ["Precision", m.precision, "Of the events flagged, how many were fraud"], ["Recall", m.recall, "Of all fraud events, how many were flagged"],
    ["F1 score", m.f1, "Balance of precision and recall"], ["False positive rate", m.false_positive_rate, "Of all normal events, how many were flagged"]];
  return (
    <dl className="grid grid-cols-2 gap-4">
      {items.map(([k, v, help]) => <div key={k}><Tip content={help}><dt className="inline cursor-help text-caption text-muted underline decoration-dotted underline-offset-4" tabIndex={0}>{k}</dt></Tip><dd className="num mt-1 text-[1.25rem] font-semibold">{percent(v, 1)}</dd></div>)}
    </dl>
  );
}
export const ConfusionLine = ({ m }: { m: Partial<Confusion> }) => <p className="num text-meta text-muted">{m.tp} caught, {m.fn} missed, {m.fp} false {m.fp === 1 ? "alarm" : "alarms"}, {m.tn} correctly ignored</p>;

export function RunSimulator() {
  const { can } = useAuth();
  if (!can("simulator:run")) return null;
  return <Button asChild variant="primary"><Link to="/simulator"><FlaskConical className="size-4" aria-hidden />Run a simulation</Link></Button>;
}
