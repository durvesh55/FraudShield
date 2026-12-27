import { useQueryClient } from "@tanstack/react-query";
import { BellRing, KeyRound, Landmark, Play, RotateCcw, Square, UserPlus } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, stream } from "@/lib/api";
import { count, dateTime, label, money, timeOnly } from "@/lib/format";
import { useAction, useGet } from "@/lib/hooks";
import type { Account, PageOf, Scenario, SimEvent, SimRun } from "@/lib/types";
import { ConfirmDialog, useToast } from "@/ui/overlays";
import { Badge, Button, Card, CardSkeleton, cx, EmptyState, Field, Input, PageHeader, Query, Select, SeverityBadge, SimulatedTag, StatusPill, TextLink } from "@/ui/primitives";
import { RiskSkyline } from "@/scene/RiskSkyline";
import { eventSkyline } from "@/scene/towers";
import { RuleCodes } from "./shared";

const ICON = { transaction: Landmark, auth_event: KeyRound, beneficiary: UserPlus };
const SPEEDS = [{ value: "20", label: "Slow: 20 events a minute" }, { value: "60", label: "Normal: 60 events a minute" }, { value: "180", label: "Fast: 180 events a minute" }, { value: "600", label: "Fastest: 600 events a minute" }];

/** Follows one run: replays what already happened, then streams until it ends. Reconnects if the connection drops. */
function useRun(id: string | null) {
  const [run, setRun] = useState<SimRun | null>(null);
  const [events, setEvents] = useState<SimEvent[]>([]);
  const [lost, setLost] = useState(false);
  const client = useQueryClient();
  useEffect(() => {
    setRun(null); setEvents([]); setLost(false);
    if (!id) return;
    const abort = new AbortController();
    void (async () => {
      let finished = false;
      for (let tries = 0; !finished && !abort.signal.aborted && tries < 5; tries++) {
        try {
          await stream(`/simulator/runs/${id}/stream`, (m) => {
            tries = 0;
            setLost(false);
            const data = JSON.parse(m.data);
            if (m.event === "item") setEvents((e) => (e.some((x) => x.id === data.id) ? e : [...e, data]));
            else { setRun(data); finished = data.status !== "running"; }
          }, abort.signal);
        } catch { if (abort.signal.aborted) return; }
        if (!finished) { setLost(true); await new Promise((r) => setTimeout(r, 1000 * (tries + 1))); }
      }
      if (!abort.signal.aborted) void client.invalidateQueries();
    })();
    return () => abort.abort();
  }, [id, client]);
  return { run, events, lost };
}

export default function Simulator() {
  const toast = useToast();
  const scenarios = useGet<Scenario[]>("/simulator/scenarios");
  const accounts = useGet<PageOf<Account>>("/transactions/accounts", { page_size: 200 });
  const runs = useGet<SimRun[]>("/simulator/runs");
  const [code, setCode] = useState("account_takeover");
  const [account, setAccount] = useState("");
  const [amount, setAmount] = useState("");
  const [speed, setSpeed] = useState("60");
  const [seed, setSeed] = useState("42");
  const [active, setActive] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const { run, events, lost } = useRun(active);
  const list = useRef<HTMLOListElement>(null);

  // Pick up a run that is already in progress, for example after reloading the page.
  const running = runs.data?.find((r) => r.status === "running")?.id;
  useEffect(() => { if (running) setActive((a) => a ?? running); }, [running]);
  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }); }, [events.length]);

  const people = accounts.data?.items.filter((a) => a.is_simulated) ?? [];
  const s = scenarios.data?.find((x) => x.code === code);
  const start = useAction(() => api.post<SimRun>("/simulator/runs", { scenario: code, account_id: account || people[0]?.id, amount: s?.uses_amount && amount ? Number(amount) : null, events_per_minute: Number(speed), seed: Number(seed) || 0 }), { success: "Simulation started", onSuccess: (r) => setActive(r.id) });
  const stop = useAction(() => api.post(`/simulator/runs/${active}/stop`), { success: "Simulation stopped" });
  const reset = useAction(() => api.post<{ transactions: number; auth_events: number; alerts: number; kept_for_incidents: number }>("/simulator/reset"), {
    onSuccess: (r) => { setConfirm(false); setActive(null); toast.success("Simulator reset", `Removed ${r.transactions} transactions, ${r.auth_events} authentication events and ${r.alerts} alerts.${r.kept_for_incidents ? ` Kept ${r.kept_for_incidents} events that belong to investigations.` : ""}`); },
  });
  const skyline = useMemo(() => eventSkyline(events), [events]);
  const isRunning = run?.status === "running" || (!!active && !run);
  const alerts = [...new Set(events.map((e) => e.alert_id).filter((x): x is string => !!x))];
  const top = events.reduce<SimEvent | null>((a, e) => ((e.risk_score ?? -1) > (a?.risk_score ?? -1) ? e : a), null);
  return (
    <>
      <PageHeader title="Simulator" meta={<SimulatedTag />} description="Play synthetic banking activity through the live detection pipeline. Nothing here touches a real account or payment."
        actions={<Button disabled={isRunning} onClick={() => setConfirm(true)}><RotateCcw className="size-4" aria-hidden />Reset environment</Button>} />
      <div className="grid items-start gap-4 lg:grid-cols-12">
        <div className="grid gap-4 lg:col-span-5">
          <Query q={scenarios} skeleton={<CardSkeleton lines={10} />}>{(all) => (
            <Card title="Scenario" flush>
              <div role="radiogroup" aria-label="Scenario" className="border-t border-line">{all.map((x) => (
                <label key={x.code} className={cx("flex cursor-pointer gap-3 border-b border-line px-5 py-3 transition-colors last:border-0 focus-within:outline-2 focus-within:-outline-offset-2 focus-within:outline-accent", x.code === code ? "bg-accent/8" : "hover:bg-elevated/60")}>
                  <input type="radio" name="scenario" className="mt-1 size-4 shrink-0 accent-[var(--accent)]" checked={x.code === code} disabled={isRunning} onChange={() => { setCode(x.code); setAmount(""); }} />
                  <span className="min-w-0"><span className="block font-medium">{x.name}</span><span className="mt-0.5 block text-meta text-muted">{x.description}</span>{x.code === code && <span className="mt-1 block text-meta">Expected: {x.expected}</span>}</span>
                </label>))}</div>
            </Card>)}</Query>
        </div>
        <div className="grid gap-4 lg:col-span-7">
          <Card title="Run settings">
            <form className="grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); start.mutate(undefined); }}>
              <Field label="Customer account">{(p) => <Select {...p} disabled={isRunning} value={account || people[0]?.id || ""} onChange={(e) => setAccount(e.target.value)} options={people.map((a) => ({ value: a.id, label: `${a.holder_name} (${a.account_ref})` }))} />}</Field>
              <Field label="Speed">{(p) => <Select {...p} disabled={isRunning} value={speed} onChange={(e) => setSpeed(e.target.value)} options={SPEEDS} />}</Field>
              <Field label="Total amount (₹)" hint={s && !s.uses_amount ? "This scenario does not use an amount" : undefined}>{(p) => <Input {...p} type="number" min={1} max={100000000} step="any" disabled={isRunning || !s?.uses_amount} placeholder={s?.uses_amount ? count(s.default_amount) : ""} value={amount} onChange={(e) => setAmount(e.target.value)} />}</Field>
              <Field label="Seed" hint="The same seed gives the same events">{(p) => <Input {...p} type="number" min={0} max={2147483647} required disabled={isRunning} value={seed} onChange={(e) => setSeed(e.target.value)} />}</Field>
              <div className="flex justify-end sm:col-span-2">{isRunning ? <Button variant="danger" loading={stop.isPending} onClick={() => stop.mutate(undefined)}><Square className="size-3.5 fill-current" aria-hidden />Stop simulation</Button> : <Button type="submit" variant="primary" disabled={!people.length || !s} loading={start.isPending}><Play className="size-4 fill-current" aria-hidden />Start simulation</Button>}</div>
            </form>
            {accounts.data && !people.length && <p className="mt-3 text-meta text-muted">This organization has no synthetic accounts to simulate. An admin can add sample accounts on the Organization page.</p>}
          </Card>
          <Card title="Live events" description={run ? `${scenarios.data?.find((x) => x.code === run.scenario)?.name ?? run.scenario} on ${run.params.holder_name}, seed ${run.seed}` : "Events appear here as they are scored"} flush
            actions={run && <span className="flex items-center gap-2 text-meta">{run.status === "running" && <span className="size-2 animate-pulse-dot rounded-full bg-accent" aria-hidden />}<StatusPill status={run.status} /><span className="num text-muted" role="status">{run.events_generated} of {run.events_total}</span></span>}>
            {lost && <p role="status" className="mx-5 mb-3 rounded-control border border-warning/40 bg-warning/10 px-4 py-2 text-meta">Connection lost. The simulation continues on the server; reconnecting.</p>}
            {run?.error && <p role="alert" className="mx-5 mb-3 rounded-control border border-critical/40 bg-critical/10 px-4 py-2 text-meta">{run.error}</p>}
            {(isRunning || events.length > 0) && <div style={{ background: "var(--band)" }}><RiskSkyline className="h-64" skyline={skyline} /><p className="px-5 pb-3 text-caption text-on-band">Each tower is one scored event, in order. Taller means a higher risk score.</p></div>}
            {events.length ? (
              <ol ref={list} aria-label="Live events" tabIndex={0} className="max-h-[28rem] divide-y divide-line overflow-y-auto border-t border-line">{events.map((e) => {
                const Icon = ICON[e.kind];
                return (
                  <li key={e.id} className="flex animate-pop items-center gap-3 px-5 py-2.5">
                    <Icon className="size-4 shrink-0 text-muted" aria-hidden />
                    <div className="min-w-0 flex-1"><p className="font-medium">{e.kind === "transaction" ? <TextLink to={`/transactions/${e.id}`}>{e.title.replace(" · ", ": ")}</TextLink> : e.title.replace(" · ", ": ")}{e.amount && <span className="num ml-2 font-normal text-muted">{money(e.amount, e.currency)}</span>}</p><p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-caption text-muted"><span className="num">{timeOnly(e.occurred_at)}</span><span>{e.label}</span>{e.rules.length > 0 && <RuleCodes codes={e.rules} max={5} />}</p></div>
                    {e.alert_id && <BellRing className="size-4 shrink-0 text-warning-text" aria-label="Raised or updated an alert" />}
                    {e.risk_level && <span className="hidden sm:block"><SeverityBadge level={e.risk_level} /></span>}
                    <span className="num w-7 text-right font-semibold">{e.risk_score ?? ""}</span>
                  </li>);
              })}</ol>
            ) : <EmptyState title={isRunning ? "Waiting for the first event" : "Nothing running"}>{!isRunning && "Choose a scenario and start it. The account takeover is a good first demonstration."}</EmptyState>}
          </Card>
          {run && events.length > 0 && (
            <Card title="Result">
              <dl className="grid grid-cols-3 gap-4"><div><dt className="text-caption text-muted">Events scored</dt><dd className="num mt-1 text-[1.25rem] font-semibold">{events.filter((e) => e.risk_score !== null).length}</dd></div><div><dt className="text-caption text-muted">Highest score</dt><dd className="mt-1 flex flex-wrap items-center gap-2"><span className="num text-[1.25rem] font-semibold">{top?.risk_score ?? "–"}</span>{top?.risk_level && <SeverityBadge level={top.risk_level} />}</dd></div><div><dt className="text-caption text-muted">Alerts</dt><dd className="num mt-1 text-[1.25rem] font-semibold">{alerts.length}</dd></div></dl>
              {alerts.length > 0 ? <div className="mt-5 flex flex-wrap gap-2">{alerts.map((id, n) => <Button key={id} asChild variant="primary"><TextLink to={`/alerts/${id}`} className="text-accent-ink! no-underline!">{alerts.length > 1 ? `Open alert ${n + 1}` : "Open the alert"}</TextLink></Button>)}</div> : !isRunning && <p className="mt-4 text-meta text-muted">No alert was raised: no score reached the threshold and no always-alert rule fired.{run.scenario === "mule_ring" && <> The ring only shows when the customers are seen together: <TextLink to="/network">open Fraud Network</TextLink>.</>}</p>}
            </Card>)}
          {!!runs.data?.length && <Card title="Recent runs" flush><ul className="divide-y divide-line border-t border-line">{runs.data.map((r) => <li key={r.id} className={cx("flex items-center gap-3 px-5 py-2.5", r.id === active && "bg-elevated/70")}><button type="button" disabled={isRunning && r.id !== active} onClick={() => setActive(r.id)} className="min-w-0 flex-1 text-left disabled:opacity-60"><span className="block font-medium">{scenarios.data?.find((x) => x.code === r.scenario)?.name ?? label(r.scenario)}</span><span className="block text-meta text-muted">{r.params.holder_name}, {dateTime(r.created_at)}</span></button>{r.alerts_generated > 0 && <Badge tone="warning">{r.alerts_generated} {r.alerts_generated === 1 ? "alert" : "alerts"}</Badge>}<StatusPill status={r.status} /></li>)}</ul></Card>}
        </div>
      </div>
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} title="Reset the simulator?" description="This deletes every event and alert created by simulation runs. Events that belong to an investigation are kept, and so is the seeded history." confirm="Reset environment" danger loading={reset.isPending} onConfirm={() => reset.mutate(undefined)} />
    </>
  );
}
