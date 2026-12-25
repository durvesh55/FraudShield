import { CheckCheck, SearchCheck, UserPlus } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { useAuth } from "@/app/auth";
import { api } from "@/lib/api";
import { count, label, money } from "@/lib/format";
import { RANGES, useAction, useAssignees, useGet, useList, useRange } from "@/lib/hooks";
import { type Alert, type AlertDetail, type IncidentDetail, LEVELS, type LinkedEvent } from "@/lib/types";
import { Dialog, DialogActions, Menu, MenuItem, MenuLabel } from "@/ui/overlays";
import { Avatar, Button, Card, CardSkeleton, Facts, Field, Input, Mono, PageHeader, Person, PriorityBadge, Query, Score, Select, SeverityBadge, StatusPill, Textarea, TextLink } from "@/ui/primitives";
import { ClearFilters, type Column, DataTable, FilterBar, FilterSelect, NoResults, SearchBox, useUrlState } from "@/ui/table";
import { AssigneeSelect, RuleCodes, RunSimulator, ScoreComposition, Tags, Time } from "./shared";

const columns: Column<Alert>[] = [
  { key: "ref", header: "Alert", cell: (a) => <span className="block min-w-44"><TextLink to={`/alerts/${a.id}`} className="block">{a.title}</TextLink><Mono className="text-muted">{a.reference}</Mono></span> },
  { key: "sev", header: "Severity", cell: (a) => <SeverityBadge level={a.severity} /> },
  { key: "score", header: "Score", sort: "risk_score", from: "sm", cell: (a) => <Score value={a.risk_score} level={a.severity} /> },
  { key: "who", header: "Customer", from: "md", cell: (a) => <>{a.holder_name}<Mono className="block text-muted">{a.account_ref}</Mono></> },
  { key: "rules", header: "Rules", from: "xl", cell: (a) => <RuleCodes codes={a.triggered_rules} /> },
  { key: "events", header: "Events", sort: "event_count", align: "right", from: "lg", cell: (a) => count(a.event_count) },
  { key: "status", header: "Status", cell: (a) => <StatusPill status={a.status} /> },
  { key: "assignee", header: "Assigned to", from: "lg", cell: (a) => <Person user={a.assignee} /> },
  { key: "seen", header: "Last activity", sort: "last_seen_at", from: "sm", cell: (a) => <Time iso={a.last_seen_at} /> },
];
const OPEN = ["new", "triaged", "in_progress", "escalated"];
const FILTERS = ["q", "status", "severity", "assignee", "range"];

export function Alerts() {
  const url = useUrlState();
  const { can } = useAuth();
  const range = useRange("90d");
  const people = useAssignees();
  const [ids, setIds] = useState<Set<string>>(new Set());
  const status = url.get("status");
  const q = useList<Alert>("/alerts", {
    ...(url.get("range") ? range.params : {}), q: url.get("q"), status: status === "all" ? undefined : status ? [status] : OPEN, severity: url.get("severity"),
    assignee: url.get("assignee"), sort: url.get("sort") || "-last_seen_at", page: url.page,
  });
  const visible = q.data?.items.filter((a) => ids.has(a.id)) ?? [];
  const assign = useAction((assignee_id: string) => api.post("/alerts/assign", { alert_ids: visible.map((a) => a.id), assignee_id }), { success: () => `${visible.length} ${visible.length === 1 ? "alert" : "alerts"} assigned`, onSuccess: () => setIds(new Set()) });
  return (
    <>
      <PageHeader title="Alerts" description="Suspicious activity waiting for a decision. Related events on one account share a single alert." />
      <Card flush>
        <FilterBar>
          <SearchBox url={url} placeholder="Search alert, customer or account" />
          <FilterSelect url={url} name="status" label="Open alerts" options={[...OPEN, "resolved"].map((v) => ({ value: v, label: label(v) })).concat({ value: "all", label: "All alerts" })} />
          <FilterSelect url={url} name="severity" label="Any severity" options={LEVELS.map((v) => ({ value: v, label: label(v.toLowerCase()) })).reverse()} />
          <FilterSelect url={url} name="assignee" label="Anyone" options={[{ value: "me", label: "Assigned to me" }, { value: "none", label: "Unassigned" }]} />
          <FilterSelect url={url} name="range" label="Any time" options={RANGES} />
          <ClearFilters url={url} names={FILTERS} />
          {visible.length > 0 && (
            <div className="flex w-full items-center gap-3 rounded-control bg-accent/10 px-3 py-2 sm:ml-auto sm:w-auto">
              <span className="num">{visible.length} selected</span>
              <Menu trigger={<Button size="sm" loading={assign.isPending}><UserPlus className="size-4" aria-hidden />Assign</Button>}><MenuLabel>Assign to</MenuLabel>{people.map((p) => <MenuItem key={p.id} onSelect={() => assign.mutate(p.id)}><Avatar name={p.full_name} />{p.full_name}</MenuItem>)}</Menu>
            </div>
          )}
        </FilterBar>
        <DataTable q={q} columns={columns} label="Alerts" url={url} defaultSort="-last_seen_at" rowLabel={(a) => a.reference}
          selection={can("alerts:write") ? { ids, set: setIds, selectable: (a) => a.status !== "resolved" } : undefined}
          empty={<NoResults url={url} names={FILTERS} title="The queue is clear" action={<RunSimulator />}>No open alerts. New ones appear as soon as a rule or score threshold is met.</NoResults>} />
      </Card>
    </>
  );
}

function EventRow({ e }: { e: LinkedEvent }) {
  const t = e.transaction, a = e.auth_event;
  return (
    <li className="relative border-l border-line pb-5 pl-6 last:pb-0">
      <span className="absolute top-1.5 -left-[5px] size-2.5 rounded-full border-2 border-surface bg-accent" aria-hidden />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-medium">{t ? <TextLink to={`/transactions/${t.id}`}>{label(t.txn_type)} of {money(t.amount, t.currency)}</TextLink> : a && `${label(a.event_type)} ${a.outcome}`}{t?.beneficiary_name && <span className="font-normal text-muted"> to {t.beneficiary_name}</span>}</p>
        <span className="flex items-center gap-3 text-meta text-muted"><Time iso={e.occurred_at} />{e.assessment && <Score value={e.assessment.score} level={e.assessment.level} />}</span>
      </div>
      {a && <p className="mt-0.5 text-meta text-muted"><Mono>{a.ip_address}</Mono>, <Mono>{a.device_id}</Mono></p>}
      <ul className="mt-1.5 space-y-1 text-meta text-muted">{e.assessment?.hits.map((h) => <li key={h.rule_code}><Mono className="mr-2 text-ink">{h.rule_code}</Mono>{h.explanation}</li>)}</ul>
    </li>
  );
}

const RESOLUTIONS = [
  { value: "true_positive", label: "True positive: fraud or attempted fraud" }, { value: "false_positive", label: "False positive: the rule was wrong" },
  { value: "benign", label: "Benign: unusual but legitimate" }, { value: "duplicate", label: "Duplicate of another alert" }];

export function AlertPage() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const q = useGet<AlertDetail>(`/alerts/${id}`, undefined, { refetchInterval: 15_000 });
  return <Query q={q} skeleton={<><CardSkeleton className="mb-4" lines={2} /><CardSkeleton lines={8} /></>}>{(a) => <AlertView a={a} canWrite={can("alerts:write")} />}</Query>;
}

function AlertView({ a, canWrite }: { a: AlertDetail; canWrite: boolean }) {
  const navigate = useNavigate();
  const [dialog, setDialog] = useState<"resolve" | "escalate" | null>(null);
  const [form, setForm] = useState({ resolution: "true_positive", note: "", title: "", description: "" });
  const status = useAction((s: string) => api.post(`/alerts/${a.id}/status`, { status: s }), { success: "Status updated" });
  const resolve = useAction(() => api.post(`/alerts/${a.id}/resolve`, { resolution: form.resolution, note: form.note }), { success: "Alert resolved", onSuccess: () => setDialog(null) });
  const escalate = useAction(() => api.post<IncidentDetail>(`/alerts/${a.id}/escalate`, { title: form.title.trim() || null, description: form.description }), { success: (i) => `${i.reference} opened`, onSuccess: (i) => void navigate(`/incidents/${i.id}`) });
  const open = a.status !== "resolved";
  const active = a.incidents.find((i) => !["resolved", "closed"].includes(i.status));
  return (
    <>
      <PageHeader meta={<><Mono className="text-muted">{a.reference}</Mono><SeverityBadge level={a.severity} /><StatusPill status={a.status} /><Tags simulated={a.is_simulated} /></>} title={a.title}
        description={<>{a.holder_name}, <Mono>{a.account_ref}</Mono>. {count(a.event_count)} linked {a.event_count === 1 ? "event" : "events"}.</>}
        actions={canWrite && open && <>
          <Button onClick={() => setDialog("resolve")}><CheckCheck className="size-4" aria-hidden />Resolve</Button>
          {active ? <Button asChild variant="primary"><TextLink to={`/incidents/${active.id}`} className="text-accent-ink! no-underline!">Open {active.reference}</TextLink></Button> : <Button variant="primary" onClick={() => setDialog("escalate")}><SearchCheck className="size-4" aria-hidden />Start investigation</Button>}
        </>} />
      <div className="grid items-start gap-4 lg:grid-cols-12">
        <div className="grid gap-4 lg:col-span-8">
          {a.top_assessment && <Card title="Highest-scoring event" description="A triage indicator, not a probability of fraud"><ScoreComposition a={a.top_assessment} />{a.top_assessment.level === "LOW" && a.severity !== "LOW" && <p className="mt-4 rounded-control bg-elevated px-4 py-3 text-meta">The score alone is low. This alert exists because a triggered rule is set to always raise one, which makes it {label(a.severity.toLowerCase()).toLowerCase()} severity at least.</p>}</Card>}
          <Card title="What happened" description="Linked events in order"><ol>{a.events.map((e) => <EventRow key={(e.transaction ?? e.auth_event)!.id} e={e} />)}</ol></Card>
        </div>
        <div className="grid gap-4 lg:col-span-4">
          <Card title="Handling">
            <div className="space-y-4">
              {canWrite && open ? <>
                <div><p className="mb-1.5 text-meta font-medium">Assigned to</p><AssigneeSelect kind="alerts" id={a.id} value={a.assignee?.id ?? null} /></div>
                {a.status !== "escalated" ? <Field label="Status">{(p) => <Select {...p} value={a.status} disabled={status.isPending} onChange={(e) => status.mutate(e.target.value)} options={["new", "triaged", "in_progress"].map((v) => ({ value: v, label: label(v) }))} />}</Field> : <p className="text-meta text-muted">This alert is being handled in {active?.reference ?? "an investigation"}.</p>}
              </> : <Facts columns={1} items={[["Assigned to", <Person key="p" user={a.assignee} />]]} />}
              {!open && <Facts columns={1} items={[["Resolution", label(a.resolution ?? "")], ["Resolved", a.resolved_at && <Time iso={a.resolved_at} full />], ["Note", a.resolution_note]]} />}
            </div>
          </Card>
          <Card title="Details"><Facts columns={1} items={[["First activity", <Time key="f" iso={a.first_seen_at} full />], ["Last activity", <Time key="l" iso={a.last_seen_at} full />], ["Triggered rules", <RuleCodes key="r" codes={a.triggered_rules} max={10} />], ["Customer history", <TextLink key="c" to={`/transactions?account=${a.account_id}`}>{a.holder_name}</TextLink>]]} /></Card>
          {a.incidents.length > 0 && <Card title="Investigations"><ul className="space-y-3">{a.incidents.map((i) => <li key={i.id} className="flex flex-wrap items-center justify-between gap-2"><TextLink to={`/incidents/${i.id}`}>{i.reference}</TextLink><span className="flex gap-1.5"><PriorityBadge priority={i.priority} /><StatusPill status={i.status} /></span></li>)}</ul></Card>}
        </div>
      </div>
      <Dialog open={dialog === "resolve"} onOpenChange={(o) => setDialog(o ? "resolve" : null)} title={`Resolve ${a.reference}`} description="Your verdict is recorded in the audit log and used to measure and train detection.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); resolve.mutate(undefined); }}>
          <Field label="Outcome">{(p) => <Select {...p} value={form.resolution} onChange={(e) => setForm({ ...form, resolution: e.target.value })} options={RESOLUTIONS} />}</Field>
          <Field label="Note" hint="Optional. What did you check?">{(p) => <Textarea {...p} maxLength={4000} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />}</Field>
          <DialogActions><Button onClick={() => setDialog(null)}>Cancel</Button><Button type="submit" variant="primary" loading={resolve.isPending}>Resolve alert</Button></DialogActions>
        </form>
      </Dialog>
      <Dialog open={dialog === "escalate"} onOpenChange={(o) => setDialog(o ? "escalate" : null)} title="Start investigation" description="Opens an investigation with this alert linked to it. Notes, evidence and the final report live there.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); escalate.mutate(undefined); }}>
          <Field label="Title">{(p) => <Input {...p} minLength={3} maxLength={200} placeholder={`${a.title}: ${a.holder_name}`} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />}</Field>
          <Field label="What do you know so far?" hint="Optional">{(p) => <Textarea {...p} maxLength={10000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />}</Field>
          <DialogActions><Button onClick={() => setDialog(null)}>Cancel</Button><Button type="submit" variant="primary" loading={escalate.isPending}>Start investigation</Button></DialogActions>
        </form>
      </Dialog>
    </>
  );
}
