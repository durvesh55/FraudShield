import { Activity, ArrowDownRight, ArrowUpRight, BellRing, KeyRound, Landmark, type LucideIcon, Minus, SearchCheck, ShieldAlert, Siren } from "lucide-react";
import { type ReactNode, useMemo, useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/app/auth";
import { RankedBars, Sparkline, TrendChart } from "@/charts/charts";
import { bucketLabel, change, count, label, moneyShort, percent } from "@/lib/format";
import { useGet, useRange } from "@/lib/hooks";
import type { Dashboard as Data, Level } from "@/lib/types";
import { RiskSkyline } from "@/scene/RiskSkyline";
import { weekFacts, weekSkyline } from "@/scene/towers";
import { Button, Card, CardSkeleton, cx, EmptyState, PageHeader, Query, SeverityBadge, Skeleton, TextLink, Tilt } from "@/ui/primitives";
import { ConfusionLine, Metrics, RangeSelect, RunSimulator, Time } from "./shared";

function Kpi({ name, value, delta, badWhenUp, note, to, icon: Mark, series, color }: { name: string; value: string; delta?: number | null; badWhenUp?: boolean; note?: ReactNode; to: string; icon: LucideIcon; series?: number[]; color?: string }) {
  const Icon = !delta ? Minus : delta > 0 ? ArrowUpRight : ArrowDownRight;
  const tone = !delta || badWhenUp === undefined ? "text-muted" : delta > 0 === badWhenUp ? "text-critical-text" : "text-success-text";
  return (
    <Tilt className="h-full overflow-hidden">
      <Link to={to} className="relative z-1 flex h-full flex-col rounded-card px-5 pt-4 pb-4">
        <span className="flex items-center justify-between gap-2 text-meta text-muted">{name}<Mark className="size-4 shrink-0" style={{ color: color ?? "var(--accent-text)" }} aria-hidden /></span>
        <span className="mt-2 font-display text-kpi font-extrabold tracking-tight">{value}</span>
        <span className="mt-1 text-caption text-muted">
          {delta !== undefined ? delta === null ? "No earlier data to compare" : <><span className={cx("num inline-flex items-center gap-0.5 align-bottom font-medium", tone)}><Icon className="size-3.5" aria-hidden />{percent(Math.abs(delta))}</span> vs previous period</> : note}
        </span>
        {series && <span className="-mx-5 mt-auto -mb-4 block pt-3"><Sparkline values={series} color={color} /></span>}
      </Link>
    </Tilt>
  );
}

/** The state of the organization at a glance: the week's activity as a city, with the same facts in words. */
function Overview({ d, currency, range }: { d: Data; currency: string; range: string }) {
  const [focus, setFocus] = useState<Level | null>(null);
  const skyline = useMemo(() => weekSkyline(d.activity_by_hour), [d.activity_by_hour]);
  const facts = useMemo(() => weekFacts(d.activity_by_hour), [d.activity_by_hour]);
  return (
    <section aria-labelledby="overview" style={{ background: "var(--band)" }} className="panel relative text-white col-span-2 grid overflow-hidden lg:col-span-12 lg:min-h-[25rem] lg:grid-cols-[minmax(0,1fr)_17rem] xl:grid-cols-[minmax(0,1fr)_19rem]">
      <RiskSkyline skyline={skyline} focus={focus} className="h-64 lg:absolute! lg:inset-y-0 lg:right-70 lg:left-[27%] xl:right-76 lg:h-auto" />
      <div className="pointer-events-none relative flex flex-col items-start p-6 pt-0 lg:p-8 [&_a]:pointer-events-auto">
        <h2 id="overview" className="max-w-[13ch] font-display text-[2rem] leading-[1.08] font-extrabold tracking-tight xl:text-[2.5rem]">
          {d.open_alerts ? `${count(d.open_alerts)} ${d.open_alerts === 1 ? "alert is" : "alerts are"} waiting for review` : "No alerts are waiting"}
        </h2>
        <p className="mt-4 max-w-[30ch] text-on-band">{count(d.kpis.transactions)} transactions worth <span className="num font-semibold text-white">{moneyShort(d.kpis.value, currency)}</span> monitored in this period.</p>
        <div className="mt-6 flex flex-wrap gap-2 lg:mt-auto lg:pt-6">
          <Button asChild variant="onBand"><Link to="/alerts"><BellRing className="size-4" aria-hidden />Review alerts</Link></Button>
        </div>
      </div>
      <div className="relative flex flex-col justify-center bg-surface p-5 text-ink lg:m-4 lg:ml-0 lg:rounded-control lg:p-4">
        <h3 className="mb-2 px-3 text-meta text-muted">Transactions by risk</h3>
        <ul>
          {[...d.risk_distribution].reverse().map((x) => (
            <li key={x.level}><Link to={`/transactions?level=${x.level}&${range}`} onMouseEnter={() => setFocus(x.level)} onMouseLeave={() => setFocus(null)} onFocus={() => setFocus(x.level)} onBlur={() => setFocus(null)}
              className="flex items-center gap-3 rounded-control px-3 py-2.5 transition-colors hover:bg-elevated">
              <SeverityBadge level={x.level} /><span className="num ml-auto text-section font-semibold">{count(x.count)}</span><span className="num w-10 text-right text-meta text-muted">{percent(d.kpis.transactions ? x.count / d.kpis.transactions : null)}</span>
            </Link></li>
          ))}
        </ul>
        {facts.busiest && <dl className="mt-3 space-y-2 border-t border-line px-3 pt-3 text-caption">
          <div><dt className="text-muted">Busiest hour</dt><dd className="font-medium">{facts.busiest}</dd></div>
          {facts.riskiest && <div><dt className="text-muted">{facts.riskiest.level[0] + facts.riskiest.level.slice(1).toLowerCase()} risk peaks</dt><dd className="font-medium">{facts.riskiest.when}</dd></div>}
        </dl>}
        <p className="mt-3 px-3 text-caption text-muted">Each tower is one hour of the week. Taller means more transactions.</p>
      </div>
    </section>
  );
}

const MEASURES = {
  transactions: { label: "Count", name: "Transactions", color: "var(--accent)" }, value: { label: "Value", name: "Value", color: "var(--accent)" },
  flagged: { label: "Suspicious", name: "Suspicious transactions", color: "var(--critical)" },
} as const;
type Measure = keyof typeof MEASURES;

function Trend({ d, currency }: { d: Data; currency: string }) {
  const [m, setM] = useState<Measure>("transactions");
  const fmt = m === "value" ? (n: number) => moneyShort(n, currency) : count;
  return (
    <Card title="Transaction trend" description={`Per ${d.range.bucket}, ${d.range.timezone.replace("_", " ")} time`} className="col-span-2 lg:col-span-8"
      actions={<div role="group" aria-label="Measure" className="flex rounded-control border border-line p-0.5">{(Object.keys(MEASURES) as Measure[]).map((k) => <button key={k} type="button" aria-pressed={m === k} onClick={() => setM(k)} className={cx("h-7 rounded-[8px] px-2.5 text-meta transition-colors", m === k ? "bg-elevated font-medium text-ink" : "text-muted hover:text-ink")}>{MEASURES[k].label}</button>)}</div>}>
      <TrendChart label={`${MEASURES[m].name} per ${d.range.bucket}`} data={d.trend.map((t) => ({ ...t, x: bucketLabel(t.bucket, d.range.bucket) }))} x="x" series={[{ key: m, name: MEASURES[m].name, color: MEASURES[m].color }]} format={fmt} />
    </Card>
  );
}

const ACTIVITY: Record<string, string> = {
  "alert.assigned": "assigned", "alert.status_changed": "updated", "alert.resolved": "resolved", "incident.created": "opened", "incident.updated": "edited",
  "incident.status_changed": "updated", "incident.assigned": "assigned", "incident.alert_linked": "linked an alert to", "incident.note_added": "added a note to", "incident.resolved": "resolved",
  "incident.reopened": "reopened", "evidence.uploaded": "added evidence to", "evidence.verified": "verified evidence in", "evidence.downloaded": "downloaded evidence from", "evidence.download_blocked": "was blocked from evidence in",
  "report.exported": "exported a report", "rule.updated": "changed rule", "weights.updated": "changed scoring weights", "simulator.started": "started a simulation", "simulator.stopped": "stopped a simulation", "simulator.reset": "reset the simulator", "model.trained": "trained a model", "model.activated": "activated a model", "model.deactivated": "deactivated a model",
};

export default function Dashboard() {
  const range = useRange();
  const { me } = useAuth();
  const q = useGet<Data>("/fraud/dashboard", range.params, { refetchInterval: 30_000 });
  const cur = me.organization.default_currency;
  const r = `range=${range.value}`;
  return (
    <>
      <PageHeader title="Command Center" description={`What needs attention at ${me.organization.name}.`} actions={<RangeSelect range={range} />} />
      <Query q={q} skeleton={<div className="grid gap-4 lg:grid-cols-12" role="status" aria-label="Loading"><Skeleton className="h-100 rounded-card lg:col-span-12" />{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28 rounded-card lg:col-span-3" />)}<CardSkeleton className="h-80 lg:col-span-8" /><CardSkeleton className="h-80 lg:col-span-4" /></div>}>
        {(d) => (
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-12">
            <Overview d={d} currency={cur} range={r} />
            <div className="min-w-0 lg:col-span-3"><Kpi icon={Siren} color="var(--critical)" name="Critical alerts" value={count(d.kpis.critical_alerts)} delta={change(d.kpis.critical_alerts, d.previous.critical_alerts)} badWhenUp to={`/alerts?severity=CRITICAL&${r}`} /></div>
            <div className="min-w-0 lg:col-span-3"><Kpi icon={SearchCheck} color="var(--indigo)" name="Open investigations" value={count(d.open_incidents)} note={d.open_incidents ? "Being worked on now" : "Nothing under investigation"} to="/incidents?status=active" /></div>
            <div className="min-w-0 lg:col-span-3"><Kpi icon={ShieldAlert} color="var(--warning)" name="Suspicious transactions" value={count(d.kpis.suspicious)} delta={change(d.kpis.suspicious, d.previous.suspicious)} badWhenUp to={`/transactions?suspicious=true&${r}`} series={d.trend.map((t) => t.flagged)} /></div>
            <div className="min-w-0 lg:col-span-3"><Kpi icon={Activity} name="Monitored transactions" value={count(d.kpis.transactions)} delta={change(d.kpis.transactions, d.previous.transactions)} to={`/transactions?${r}`} series={d.trend.map((t) => t.transactions)} /></div>

            <Trend d={d} currency={cur} />
            <Card title="Top detection rules" description="Times each rule fired" className="col-span-2 lg:col-span-4" actions={<TextLink to="/detection" className="text-meta">Configure</TextLink>}>
              {d.top_rules.length ? <RankedBars rows={d.top_rules.map((x) => ({ key: x.code, label: <><span className="mr-2 font-mono text-caption text-muted">{x.code}</span>{x.name}</>, value: x.hits }))} /> : <EmptyState title="No rule has fired in this period" />}
            </Card>

            <Card title="Recent security events" description="Latest activity with a risk signal" className="col-span-2 lg:col-span-7" flush>
              {d.recent_events.length === 0 ? <EmptyState title="No risky activity yet" action={<RunSimulator />}>Events appear here as soon as a detection rule fires.</EmptyState> : (
                <ul className="divide-y divide-line border-t border-line">
                  {d.recent_events.slice(0, 7).map((e) => {
                    const body = <><span className="flex size-8 shrink-0 items-center justify-center rounded-control bg-elevated text-muted">{e.kind === "transaction" ? <Landmark className="size-4" aria-hidden /> : <KeyRound className="size-4" aria-hidden />}</span><span className="min-w-0 flex-1"><span className="block truncate font-medium">{label(e.what)}{e.kind === "auth_event" && ` ${e.outcome}`}</span><span className="block truncate text-meta text-muted">{e.holder_name}, <Time iso={e.occurred_at} ago /></span></span><SeverityBadge level={e.risk_level} /><span className="num w-7 text-right font-semibold">{e.risk_score}</span></>;
                    return <li key={e.id}><Link className="flex items-center gap-3 px-5 py-2.5 transition-colors hover:bg-elevated/60" to={e.kind === "transaction" ? `/transactions/${e.id}` : "/authentication"}>{body}</Link></li>;
                  })}
                </ul>
              )}
            </Card>
            <div className="col-span-2 flex min-w-0 flex-col gap-4 lg:col-span-5">
            <Card title="Detection performance" description="On labelled simulator events" actions={<TextLink to="/analytics" className="text-meta">Details</TextLink>}>
              {d.performance.rules.labelled ? <div className="space-y-4"><Metrics m={d.performance.rules} /><ConfusionLine m={d.performance.rules} /><p className="text-caption text-muted">Synthetic data only. Not a measure of real-world accuracy.</p></div> : <EmptyState title="Nothing to measure yet">Run a simulation to compare alerts with known outcomes.</EmptyState>}
            </Card>
            <Card title="Analyst activity" className="flex-1" flush>
              {d.recent_activity.length ? (
                <ul className="divide-y divide-line border-t border-line">
                  {d.recent_activity.slice(0, 5).map((a) => {
                    const ref = a.reference ?? (a.action === "rule.updated" ? a.target_id : null);
                    const to = a.target_type === "alert" || a.target_type === "incident" ? `/${a.target_type}s/${a.target_id}` : null;
                    return <li key={a.id} className="flex items-baseline justify-between gap-4 px-5 py-2.5 text-meta"><span className="min-w-0"><span className="font-medium">{a.actor}</span> <span className="text-muted">{ACTIVITY[a.action] ?? label(a.action)}</span> {ref && (to ? <TextLink to={to}>{ref}</TextLink> : <span className="font-medium">{ref}</span>)}</span><span className="shrink-0 text-muted"><Time iso={a.created_at} ago /></span></li>;
                  })}
                </ul>
              ) : <EmptyState title="No analyst activity yet">Assignments, notes and resolutions show up here.</EmptyState>}
            </Card>
            </div>
          </div>
        )}
      </Query>
    </>
  );
}
