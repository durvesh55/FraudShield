import { ArrowRight, FlaskConical } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { count, money, percent } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { Backtest } from "@/lib/types";
import { Dialog, DialogActions } from "@/ui/overlays";
import { Badge, Button, cx, ErrorState, Select, Skeleton, TextLink } from "@/ui/primitives";
import { Time } from "./shared";

/** What to try: the same fields the settings themselves take. */
export type Proposal = { rules: Record<string, { enabled?: boolean; alert_always?: boolean; thresholds?: Record<string, number> }> } | { weights: Record<string, number> };

const PERIODS = [{ value: "7", label: "Last 7 days" }, { value: "30", label: "Last 30 days" }, { value: "90", label: "Last 90 days" }];

/** `better` says which direction is good news; null when it depends. */
function Compare({ name, now, then, better, format = count }: { name: string; now: number | null; then: number | null; better: "up" | "down" | null; format?: (n: number) => string }) {
  const diff = (then ?? 0) - (now ?? 0);
  const tone = !diff || !better ? "text-ink" : diff > 0 === (better === "up") ? "text-success-text" : "text-critical-text";
  const show = (n: number | null) => (n === null ? "–" : format(n));
  return (
    <div className="rounded-control border border-line p-4">
      <dt className="text-meta text-muted">{name}</dt>
      <dd className="mt-1 flex items-center gap-2"><span className="num text-muted"><span className="sr-only">Today </span>{show(now)}</span><ArrowRight className="size-4 text-muted" aria-hidden /><span className={cx("num font-display text-kpi font-extrabold", tone)}><span className="sr-only">With the change </span>{show(then)}</span></dd>
    </div>
  );
}

export function TryButton({ title, proposal, onSave, saving, disabled }: { title: string; proposal: () => Proposal; onSave: () => void; saving: boolean; disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const [days, setDays] = useState("30");
  const run = useAction((d: string) => api.post<Backtest>("/detection-rules/backtest", { ...proposal(), days: Number(d) }));
  const start = (d: string) => { setDays(d); run.mutate(d); };
  const r = run.isPending ? undefined : run.data;
  const p = r?.current.performance;
  const n = r?.proposed.performance;
  return (
    <>
      <Button size="sm" disabled={disabled} onClick={() => { setOpen(true); start(days); }}><FlaskConical className="size-3.5" aria-hidden />Try on past events</Button>
      <Dialog wide open={open} onOpenChange={setOpen} title={title} description="Replays past events with today's settings and with your change. Nothing is saved.">
        <Select aria-label="Period to test" className="w-44" value={days} onChange={(e) => start(e.target.value)} options={PERIODS} />
        <div className="mt-4" aria-live="polite">
          {run.isError ? <ErrorState error={run.error} onRetry={() => start(days)} /> : !r ? <div role="status" aria-label="Replaying events"><Skeleton className="h-24" /><Skeleton className="mt-3 h-40" /></div> : <>
            <p className="mb-3 font-medium">{r.newly_flagged + r.no_longer_flagged === 0 ? "This change would not have altered which transactions are flagged." : [r.newly_flagged && `${count(r.newly_flagged)} more ${r.newly_flagged === 1 ? "transaction" : "transactions"} flagged`, r.no_longer_flagged && `${count(r.no_longer_flagged)} no longer flagged`].filter(Boolean).join(", ") + "."}</p>
            <dl className="grid gap-3 sm:grid-cols-3">
              <Compare name="Alerts" now={r.current.alerts} then={r.proposed.alerts} better={null} />
              <Compare name="Fraud missed" now={r.labelled ? p!.fn : null} then={r.labelled ? n!.fn : null} better="down" />
              <Compare name="False alarms" now={r.labelled ? p!.fp : null} then={r.labelled ? n!.fp : null} better="down" />
            </dl>
            {r.changes.length > 0 && <div className="mt-5"><h3 className="font-medium">Transactions that change{r.newly_flagged + r.no_longer_flagged > r.changes.length && ` (${r.changes.length} of ${count(r.newly_flagged + r.no_longer_flagged)})`}</h3>
              <ul className="mt-2 divide-y divide-line border-y border-line">{r.changes.map((c) => (
                <li key={c.transaction_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2.5 text-meta">
                  <span className="min-w-40 flex-1"><TextLink to={`/transactions/${c.transaction_id}`}>{c.holder_name}</TextLink><span className="block text-muted"><span className="num">{money(c.amount, c.currency)}</span>, <Time iso={c.occurred_at} /></span></span>
                  {c.known_outcome && <Badge>{c.known_outcome === "fraud" ? "Known fraud" : "Known normal"}</Badge>}
                  <span className="num">Score {c.score_before} to {c.score_after}</span>
                  <Badge tone={c.now_flagged ? "indigo" : "neutral"}>{c.now_flagged ? "Now flagged" : "No longer flagged"}</Badge>
                </li>))}</ul></div>}
            <p className="mt-4 text-caption text-muted">Replayed {count(r.events)} events, {count(r.transactions)} of them transactions.{r.matches_recorded !== null && ` With today's settings ${percent(r.matches_recorded, 1)} of events get the same score as on record; those scored under earlier settings differ.`} {r.labelled ? r.note : "None of these transactions has a known outcome, so missed fraud and false alarms cannot be measured."}</p>
          </>}
        </div>
        <DialogActions><Button onClick={() => setOpen(false)}>Keep editing</Button><Button variant="primary" loading={saving} onClick={onSave}>Save this change</Button></DialogActions>
      </Dialog>
    </>
  );
}
