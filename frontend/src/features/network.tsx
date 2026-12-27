import { ArrowLeftRight, Fingerprint, Globe, Landmark, type LucideIcon, SearchCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { useAuth } from "@/app/auth";
import { api } from "@/lib/api";
import { count, dateTime, initials, money, moneyShort } from "@/lib/format";
import { useAction, useGet, useRange } from "@/lib/hooks";
import type { FraudNetwork, IncidentDetail, NetworkGroup } from "@/lib/types";
import { Badge, Button, Card, cx, EmptyState, Mono, PageHeader, Query, Score, Skeleton, TextLink } from "@/ui/primitives";
import { useUrlState } from "@/ui/table";
import { RangeSelect, RunSimulator, Tags, Time } from "./shared";

const KIND: Record<NetworkGroup["shared"][number]["kind"], { name: string; icon: LucideIcon }> = {
  device: { name: "Device", icon: Fingerprint }, ip: { name: "IP address", icon: Globe }, payee: { name: "New payee", icon: Landmark },
};
const list = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)}`);
function headline(g: NetworkGroup) {
  const kinds = [...new Set(g.shared.map((s) => s.kind))].map((k) => ({ device: "a device", ip: "an IP address", payee: "a new payee" })[k]);
  return `${count(g.customers.length)} customers share ${list(kinds)}`;
}

const W = 760, H = 440;
/** Shared things in the middle, customers around them. Positions depend only on the data, so the picture never jumps. */
function layout(g: NetworkGroup) {
  const ring = (n: number, i: number, rx: number, ry: number, turn: number) => {
    const a = turn + (i / n) * Math.PI * 2;
    return { x: W / 2 + Math.cos(a) * rx, y: H / 2 - 8 + Math.sin(a) * ry };
  };
  const at = new Map<string, { x: number; y: number }>();
  const few = g.shared.length <= 3;
  g.shared.forEach((s, i) => at.set(s.id, g.shared.length === 1 ? { x: W / 2, y: H / 2 - 8 } : ring(g.shared.length, i, few ? 88 : 150, few ? 62 : 90, -Math.PI / 2)));
  g.customers.forEach((c, i) => at.set(c.id, ring(g.customers.length, i, W / 2 - 95, H / 2 - 52, -Math.PI * 0.82)));
  return at;
}

/** The same links as the lists beside and below it, so it is hidden from assistive technology. */
function Graph({ g, focus, onFocus }: { g: NetworkGroup; focus: string | null; onFocus: (id: string | null) => void }) {
  const at = useMemo(() => layout(g), [g]);
  const near = useMemo(() => new Set(g.links.filter((l) => l.account_id === focus || l.shared_id === focus).flatMap((l) => [l.account_id, l.shared_id])), [g, focus]);
  const dim = (id: string) => focus !== null && id !== focus && !near.has(id);
  const top = Math.max(1, ...g.links.map((l) => l.amount));
  const named = g.customers.length <= 12;
  const node = (id: string) => ({ onMouseEnter: () => onFocus(id), onMouseLeave: () => onFocus(null), className: cx("transition-opacity duration-200", dim(id) && "opacity-25") });
  return (
    <svg aria-hidden viewBox={`0 0 ${W} ${H}`} className="h-auto w-full">
      {g.links.map((l) => {
        const a = at.get(l.account_id)!, b = at.get(l.shared_id)!;
        const off = focus !== null && l.account_id !== focus && l.shared_id !== focus;
        const bend = { x: (a.x + b.x) / 2 + (b.y - a.y) * 0.12, y: (a.y + b.y) / 2 - (b.x - a.x) * 0.12 };
        const d = `M${a.x} ${a.y} Q${bend.x} ${bend.y} ${b.x} ${b.y}`;
        return (
          <g key={`${l.account_id}${l.shared_id}`} fill="none" strokeLinecap="round" className={cx("transition-opacity duration-200", off && "opacity-15")}>
            <path d={d} stroke="#ffffff" strokeOpacity={0.28} strokeWidth={1.5 + (l.amount / top) * 4} />
            {l.amount > 0 && <path d={d} stroke="var(--scene-bars)" strokeWidth={2.5} strokeDasharray="4 22" className="edge-flow" />}
          </g>);
      })}
      {g.shared.map((s) => {
        const { x, y } = at.get(s.id)!, Icon = KIND[s.kind].icon;
        return <g key={s.id} {...node(s.id)}><circle cx={x} cy={y} r={31} fill="var(--scene-bars)" fillOpacity={0.2} /><circle cx={x} cy={y} r={23} fill="var(--scene-bars)" /><Icon x={x - 11} y={y - 11} width={22} height={22} color="#0b2a6b" /></g>;
      })}
      {g.customers.map((c) => {
        const { x, y } = at.get(c.id)!;
        return (
          <g key={c.id} {...node(c.id)}>
            <circle cx={x} cy={y} r={24} fill="#fff" /><text x={x} y={y + 5} textAnchor="middle" fontSize={14} fontWeight={700} fill="#1a2fd0">{initials(c.holder_name)}</text>
            {c.open_alerts.length > 0 && <circle cx={x + 18} cy={y - 17} r={7} fill="var(--critical)" stroke="#fff" strokeWidth={2} />}
            {(named || focus === c.id) && <text x={x} y={y + 43} textAnchor="middle" fontSize={14} fontWeight={600} fill="#fff" stroke="#1a45dc" strokeWidth={5} strokeLinejoin="round" paintOrder="stroke">{c.holder_name}</text>}
          </g>);
      })}
    </svg>
  );
}

function OpenInvestigation({ g }: { g: NetworkGroup }) {
  const navigate = useNavigate();
  const open = useAction(() => api.post<IncidentDetail>("/incidents", {
    title: headline(g), priority: "high", alert_ids: g.customers.flatMap((c) => c.open_alerts.filter((a) => !a.incident_id).map((a) => a.id)).slice(0, 100),
    description: [
      `Found in Fraud Network. Activity from ${dateTime(g.first_seen)} to ${dateTime(g.last_seen)}.`,
      `Customers:\n${g.customers.map((c) => `- ${c.holder_name} (${c.account_ref})`).join("\n")}`,
      `Shared:\n${g.shared.map((s) => `- ${KIND[s.kind].name}: ${s.label}${s.detail ? ` (${s.detail})` : ""}, ${s.customers} customers`).join("\n")}`,
      `${g.transfers} linked transfers worth ${money(g.value, g.currency)}. ${g.transfers_alerted} of them raised an alert.${g.is_simulated ? "\nSIMULATED activity." : ""}`,
    ].join("\n\n").slice(0, 10_000),
  }), { success: (i) => `${i.reference} opened`, onSuccess: (i) => void navigate(`/incidents/${i.id}`) });
  return <Button variant="onBand" loading={open.isPending} onClick={() => open.mutate(undefined)}><SearchCheck className="size-4" aria-hidden />Open investigation</Button>;
}

function Group({ g }: { g: NetworkGroup }) {
  const { can } = useAuth();
  const [focus, setFocus] = useState<string | null>(null);
  const hot = (id: string) => ({ onMouseEnter: () => setFocus(id), onMouseLeave: () => setFocus(null), onFocus: () => setFocus(id), onBlur: () => setFocus(null) });
  const names = new Map(g.customers.map((c) => [c.id, c.holder_name]));
  const quiet = g.transfers > 0 && g.transfers_alerted === 0;
  return (
    <>
      <section aria-labelledby="group" style={{ background: "var(--band)" }} className="panel grid overflow-hidden text-white lg:grid-cols-[minmax(0,1fr)_19rem]">
        <div className="flex flex-col p-6 lg:p-8">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="max-w-[34rem]"><h2 id="group" className="font-display text-[1.75rem] leading-tight font-extrabold tracking-tight">{headline(g)}</h2>
              <p className="mt-2 text-on-band">{g.transfers ? <>{count(g.transfers)} linked {g.transfers === 1 ? "transfer" : "transfers"} worth <span className="num font-semibold text-white">{moneyShort(g.value, g.currency)}</span>. {quiet ? "None raised an alert: each one looked normal by itself." : `${count(g.transfers_alerted)} raised an alert.`}</> : "No transfers through what they share yet."}</p></div>
            {can("incidents:write") && <OpenInvestigation g={g} />}
          </div>
          <div className="mx-auto mt-2 w-full max-w-[52rem]"><Graph g={g} focus={focus} onFocus={setFocus} /></div>
        </div>
        <div className="bg-surface p-5 text-ink lg:m-4 lg:ml-0 lg:rounded-control">
          <h3 className="text-meta text-muted">What they share</h3>
          <ul className="mt-2 -mx-2">{g.shared.map((s) => { const Icon = KIND[s.kind].icon; return (
            <li key={s.id} {...hot(s.id)} className="flex gap-3 rounded-control px-2 py-3 transition-colors hover:bg-elevated"><span className="flex size-9 shrink-0 items-center justify-center rounded-control bg-mint/40"><Icon className="size-4.5" aria-hidden /></span>
              <span className="min-w-0"><span className="block text-caption text-muted">{KIND[s.kind].name}</span><span className="block font-medium break-words">{s.label}</span>{s.detail && <Mono className="block text-muted">{s.detail}</Mono>}
                <span className="block text-meta text-muted">{count(s.customers)} customers, {s.kind === "payee" ? `${money(s.amount, g.currency, 0)} received` : `${count(s.events)} events${s.failures ? `, ${count(s.failures)} failed` : ""}`}</span></span></li>); })}</ul>
          <p className="mt-3 border-t border-line pt-3 text-caption text-muted">A link is a reason to look, not proof. Families can share a phone or a network.</p>
        </div>
      </section>
      <div className="mt-4 grid items-start gap-4 lg:grid-cols-12">
        <Card title="Customers" className="lg:col-span-5" actions={<Tags simulated={g.is_simulated} />} flush>
          <ul className="divide-y divide-line border-t border-line">{g.customers.map((c) => (
            <li key={c.id} {...hot(c.id)} className="flex items-center gap-3 px-5 py-3 transition-colors hover:bg-elevated/60"><span className="min-w-0 flex-1"><TextLink to={`/transactions?account=${c.id}`}>{c.holder_name}</TextLink><span className="block text-meta text-muted"><Mono>{c.account_ref}</Mono>, {c.branch_city}</span></span>
              {c.open_alerts.length ? <TextLink to={c.open_alerts.length === 1 ? `/alerts/${c.open_alerts[0]!.id}` : `/alerts?q=${encodeURIComponent(c.account_ref)}`} className="text-meta">{c.open_alerts.length === 1 ? c.open_alerts[0]!.reference : `${c.open_alerts.length} open alerts`}</TextLink> : <span className="text-meta text-muted">No open alerts</span>}</li>))}</ul>
        </Card>
        <Card title="Linked transfers" description={g.transfers > g.recent_transfers.length ? `Latest ${g.recent_transfers.length} of ${count(g.transfers)}` : "Payments made through what they share"} className="lg:col-span-7" flush>
          {g.recent_transfers.length ? <div tabIndex={0} role="region" aria-label="Linked transfers" className="max-h-96 overflow-auto border-t border-line"><table className="w-full text-left">
            <thead><tr className="text-meta text-muted">{["Customer", "Amount", "Time", "Score", "Alert"].map((h) => <th key={h} scope="col" className={cx("px-3 py-2.5 font-medium first:pl-5 last:pr-5", h === "Amount" && "text-right", h === "Time" && "hidden sm:table-cell")}>{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-line border-t border-line">{g.recent_transfers.map((t) => <tr key={t.id}><td className="py-2.5 pl-5 pr-3"><TextLink to={`/transactions/${t.id}`}>{names.get(t.account_id)}</TextLink></td><td className="num px-3 text-right">{money(t.amount, t.currency)}</td><td className="hidden px-3 sm:table-cell"><Time iso={t.occurred_at} /></td><td className="px-3"><Score value={t.risk_score} level={t.risk_level} /></td><td className="px-3 pr-5">{t.alerted ? <Badge tone="warning">Raised</Badge> : <span className="text-muted">None</span>}</td></tr>)}</tbody>
          </table></div> : <EmptyState icon={ArrowLeftRight} title="No linked transfers">These customers share access, but no payment has gone through it.</EmptyState>}
        </Card>
      </div>
    </>
  );
}

export default function Network() {
  const range = useRange("30d");
  const url = useUrlState();
  const { can } = useAuth();
  const q = useGet<FraudNetwork>("/fraud/network", range.params, { refetchInterval: 60_000 });
  return (
    <>
      <PageHeader title="Fraud Network" description="Customers linked by the same device, IP address or newly added payee. This shows rings that look harmless one transaction at a time." actions={<RangeSelect range={range} />} />
      <Query q={q} skeleton={<div role="status" aria-label="Loading"><Skeleton className="h-120 rounded-card" /></div>}>{(d) => {
        const g = d.groups.find((x) => x.id === url.get("group")) ?? d.groups[0];
        return (
          <>
            {d.groups.length > 1 && <div role="group" aria-label="Linked groups" className="mb-4 flex gap-3 overflow-x-auto p-1">{d.groups.map((x) => (
              <button key={x.id} type="button" aria-pressed={x.id === g?.id} onClick={() => url.set({ group: x.id })} className={cx("min-w-60 shrink-0 rounded-card border bg-surface px-4 py-3 text-left transition-colors", x.id === g?.id ? "border-accent ring-1 ring-accent" : "border-line hover:bg-elevated")}>
                <span className="block font-medium">{count(x.customers.length)} customers</span><span className="block text-meta text-muted">{x.transfers ? <><span className="num">{moneyShort(x.value, x.currency)}</span> in {count(x.transfers)} {x.transfers === 1 ? "transfer" : "transfers"}</> : "No linked transfers"}</span><span className="block text-meta text-muted">Last seen <Time iso={x.last_seen} ago /></span>
              </button>))}</div>}
            {g ? <Group key={g.id} g={g} /> : <Card><EmptyState title="No linked customers in this period" action={can("simulator:run") && <RunSimulator />}>No two customers used the same device or address, or added the same payee. Run the mule ring scenario to see one.</EmptyState></Card>}
            {(d.ignored_hubs > 0 || d.total_groups > d.groups.length) && <p className="mt-4 text-meta text-muted">{d.total_groups > d.groups.length && `Showing the largest ${d.groups.length} of ${count(d.total_groups)} groups. `}{d.ignored_hubs > 0 && `Left out ${count(d.ignored_hubs)} shared by more than ${d.hub_limit} customers, such as a branch network or a common payee.`}</p>}
          </>);
      }}</Query>
    </>
  );
}
