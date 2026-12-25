import { Columns, RankedBars } from "@/charts/charts";
import { bucketLabel, count, label, percent } from "@/lib/format";
import { useGet, useRange } from "@/lib/hooks";
import { type DetectionAnalytics, LEVELS } from "@/lib/types";
import { Card, CardSkeleton, EmptyState, LEVEL_VAR, Mono, PageHeader, Query } from "@/ui/primitives";
import { ConfusionLine, Metrics, RangeSelect, RunSimulator } from "./shared";

const th = "px-3 py-2.5 font-medium first:pl-5 last:pr-5";
const td = "px-3 py-2.5 first:pl-5 last:pr-5";
export default function Analytics() {
  const range = useRange("30d");
  const q = useGet<DetectionAnalytics>("/fraud/analytics", range.params);
  return (
    <>
      <PageHeader title="Detection Analytics" description="Which rules fire, how scores are spread, and where detection gets it wrong." actions={<RangeSelect range={range} />} />
      <Query q={q} skeleton={<div className="grid gap-4 lg:grid-cols-2"><CardSkeleton lines={8} /><CardSkeleton lines={8} /></div>}>{(d) => (
        <div className="grid gap-4 lg:grid-cols-12">
          <Card title="Accuracy on simulated events" description="Alerts compared with the simulator's known outcomes" className="lg:col-span-5">{d.rules_performance.labelled ? <div className="space-y-4"><Metrics m={d.rules_performance} /><ConfusionLine m={d.rules_performance} /><p className="text-meta text-muted">{d.note}</p></div> : <EmptyState title="No labelled events in this period" action={<RunSimulator />}>Accuracy can only be measured where the true outcome is known.</EmptyState>}</Card>
          <Card title="Analyst decisions" description="Resolved alerts by outcome" className="lg:col-span-3">{d.analyst.resolved ? <><RankedBars rows={Object.entries(d.analyst.by_resolution).map(([k, v]) => ({ key: k, label: label(k), value: v }))} /><p className="mt-5 text-meta text-muted">{percent(d.analyst.confirmed_rate)} of decided alerts were confirmed as fraud.</p></> : <EmptyState title="No resolved alerts yet" />}</Card>
          <Card title="Scores by attack scenario" className="lg:col-span-4" flush>{d.scenarios.length ? <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Scores by scenario"><table className="num w-full text-left text-meta"><thead><tr className="border-y border-line bg-elevated/50 text-muted"><th className={th}>Scenario</th><th className={`${th} text-right`}>Transactions</th><th className={`${th} text-right`}>Average</th><th className={`${th} text-right`}>Highest</th></tr></thead><tbody>{d.scenarios.map((s) => <tr key={s.scenario} className="border-b border-line last:border-0"><td className={td}>{label(s.scenario)}</td><td className={`${td} text-right`}>{count(s.transactions)}</td><td className={`${td} text-right`}>{s.avg_score}</td><td className={`${td} text-right font-medium`}>{s.max_score}</td></tr>)}</tbody></table></div> : <EmptyState title="No simulated attacks in this period" action={<RunSimulator />} />}</Card>
          <Card title="Alerts by severity" description={`Per ${d.range.bucket}, by last activity`} className="lg:col-span-7">{d.alert_trend.length ? <Columns stacked label="Alerts by severity over time" x="x" data={d.alert_trend.map((t) => ({ ...t, x: bucketLabel(t.bucket, d.range.bucket) }))} series={LEVELS.map((l) => ({ key: l, name: label(l.toLowerCase()), color: LEVEL_VAR[l] }))} /> : <EmptyState title="No alerts in this period" />}</Card>
          <Card title="Score distribution" description="Transactions by risk score" className="lg:col-span-5"><Columns label="Transactions by risk score" x="range" data={d.score_histogram} series={[{ key: "count", name: "Transactions", color: "var(--accent)" }]} /></Card>
          <Card title="False positives by rule" description="How often each rule fired on events the simulator marked normal" className="lg:col-span-7" flush>{d.rule_false_positives.length ? <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="False positives by rule"><table className="num w-full text-left text-meta"><thead><tr className="border-y border-line bg-elevated/50 text-muted"><th className={th}>Rule</th><th className={`${th} text-right`}>Fired</th><th className={`${th} text-right`}>On normal events</th><th className={`${th} text-right`}>Share</th></tr></thead><tbody>{d.rule_false_positives.map((r) => <tr key={r.code} className="border-b border-line last:border-0"><td className={td}><Mono className="mr-2 text-muted">{r.code}</Mono>{r.name}</td><td className={`${td} text-right`}>{count(r.total)}</td><td className={`${td} text-right`}>{count(r.on_normal)}</td><td className={`${td} text-right font-medium`}>{percent(r.share)}</td></tr>)}</tbody></table></div> : <EmptyState title="Nothing to compare yet" />}<p className="px-5 py-4 text-meta text-muted">A rule firing on a normal event only adds points. It raises an alert when the total reaches the threshold or the rule is set to always alert.</p></Card>
          <Card title="Rules by activity" description="Times each rule fired" className="lg:col-span-5">{d.top_rules.length ? <RankedBars rows={d.top_rules.map((r) => ({ key: r.code, label: <><Mono className="mr-2 text-muted">{r.code}</Mono>{r.name}</>, value: r.hits }))} /> : <EmptyState title="No rule has fired" />}</Card>
        </div>
      )}</Query>
    </>
  );
}
