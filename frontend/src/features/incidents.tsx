import { CheckCheck, FileDown, FilePlus2, Landmark, KeyRound, Plus, RotateCcw, UserCog } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { useAuth } from "@/app/auth";
import { api } from "@/lib/api";
import { count, label } from "@/lib/format";
import { useAction, useGet, useList } from "@/lib/hooks";
import type { Alert, Incident, IncidentDetail, PageOf, TimelineEntry } from "@/lib/types";
import { ConfirmDialog, Dialog, DialogActions, Tabs } from "@/ui/overlays";
import { Avatar, Button, Card, CardSkeleton, EmptyState, Facts, Field, Input, Mono, PageHeader, Person, PriorityBadge, Query, Score, Select, SeverityBadge, StatusPill, Textarea, TextLink } from "@/ui/primitives";
import { ClearFilters, type Column, DataTable, FilterBar, FilterSelect, NoResults, SearchBox, useUrlState } from "@/ui/table";
import { EvidenceList, EvidenceUpload } from "./evidence";
import { AssigneeSelect, DownloadButton, RuleCodes, Time } from "./shared";

const PRIORITIES = ["critical", "high", "medium", "low"].map((v) => ({ value: v, label: label(v) }));
const ACTIVE = ["open", "investigating", "contained"];
const FILTERS = ["q", "status", "priority", "assignee"];
const columns: Column<Incident>[] = [
  { key: "t", header: "Investigation", cell: (i) => <span className="block min-w-48"><TextLink to={`/incidents/${i.id}`} className="block">{i.title}</TextLink><Mono className="text-muted">{i.reference}</Mono></span> },
  { key: "p", header: "Priority", cell: (i) => <PriorityBadge priority={i.priority} /> },
  { key: "s", header: "Status", cell: (i) => <StatusPill status={i.status} /> },
  { key: "a", header: "Assigned to", from: "md", cell: (i) => <Person user={i.assignee} /> },
  { key: "n", header: "Alerts", align: "right", from: "lg", cell: (i) => count(i.alert_count) },
  { key: "e", header: "Evidence", align: "right", from: "lg", cell: (i) => count(i.evidence_count) },
  { key: "c", header: "Opened", sort: "created_at", from: "lg", cell: (i) => <Time iso={i.created_at} /> },
  { key: "u", header: "Updated", sort: "updated_at", from: "sm", cell: (i) => <Time iso={i.updated_at} ago /> },
];

export function Incidents() {
  const url = useUrlState();
  const { can, me } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ title: "", description: "", priority: "medium" });
  const status = url.get("status");
  const q = useList<Incident>("/incidents", { q: url.get("q"), status: status === "active" ? ACTIVE : status ? [status] : undefined, priority: url.get("priority"), assignee: url.get("assignee"), sort: url.get("sort") || "-updated_at", page: url.page });
  const create = useAction(() => api.post<IncidentDetail>("/incidents", { ...form, assignee_id: me.id }), { success: (i) => `${i.reference} opened`, onSuccess: (i) => void navigate(`/incidents/${i.id}`) });
  return (
    <>
      <PageHeader title="Investigations" description="Cases opened from alerts or by hand, with their notes, evidence and outcome." actions={can("incidents:write") && <Button variant="primary" onClick={() => setOpen(true)}><Plus className="size-4" aria-hidden />New investigation</Button>} />
      <Card flush>
        <FilterBar>
          <SearchBox url={url} placeholder="Search title or reference" />
          <FilterSelect url={url} name="status" label="Any status" options={[{ value: "active", label: "All active" }, ...[...ACTIVE, "resolved", "closed"].map((v) => ({ value: v, label: label(v) }))]} />
          <FilterSelect url={url} name="priority" label="Any priority" options={PRIORITIES} />
          <FilterSelect url={url} name="assignee" label="Anyone" options={[{ value: "me", label: "Assigned to me" }]} />
          <ClearFilters url={url} names={FILTERS} />
        </FilterBar>
        <DataTable q={q} columns={columns} label="Investigations" url={url} defaultSort="-updated_at" empty={<NoResults url={url} names={FILTERS} title="No investigations yet">Open an alert and choose “Start investigation”, or create one by hand.</NoResults>} />
      </Card>
      <Dialog open={open} onOpenChange={setOpen} title="New investigation" description="It will be assigned to you. You can link alerts afterwards.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate(undefined); }}>
          <Field label="Title">{(p) => <Input {...p} required minLength={3} maxLength={200} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />}</Field>
          <Field label="Priority">{(p) => <Select {...p} value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} options={PRIORITIES} />}</Field>
          <Field label="Description" hint="Optional">{(p) => <Textarea {...p} maxLength={10000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />}</Field>
          <DialogActions><Button onClick={() => setOpen(false)}>Cancel</Button><Button type="submit" variant="primary" loading={create.isPending}>Create investigation</Button></DialogActions>
        </form>
      </Dialog>
    </>
  );
}

export function IncidentPage() {
  const { id = "" } = useParams();
  const q = useGet<IncidentDetail>(`/incidents/${id}`);
  return <Query q={q} skeleton={<><CardSkeleton className="mb-4" lines={2} /><CardSkeleton lines={8} /></>}>{(i) => <IncidentView i={i} />}</Query>;
}

const RESOLUTIONS = [{ value: "confirmed_fraud", label: "Confirmed fraud" }, { value: "false_positive", label: "False positive" }, { value: "customer_error", label: "Customer error" }, { value: "inconclusive", label: "Inconclusive" }];

function IncidentView({ i }: { i: IncidentDetail }) {
  const { can } = useAuth();
  const url = useUrlState();
  const [dialog, setDialog] = useState<"resolve" | "edit" | "link" | "close" | null>(null);
  const [res, setRes] = useState({ resolution: "confirmed_fraud", summary: "" });
  const [edit, setEdit] = useState({ title: i.title, description: i.description, priority: i.priority as string });
  const write = can("incidents:write");
  const live = !["resolved", "closed"].includes(i.status);
  const base = `/incidents/${i.id}`;
  const done = () => setDialog(null);
  const patch = useAction((body: object) => api.patch(base, body), { success: "Investigation updated", onSuccess: done });
  const resolve = useAction(() => api.post(`${base}/resolve`, res), { success: `${i.reference} resolved`, onSuccess: done });
  const next = { open: ["open", "investigating", "contained"], investigating: ["open", "investigating", "contained"], contained: ["investigating", "contained"], resolved: [], closed: [] }[i.status];
  return (
    <>
      <PageHeader meta={<><Mono className="text-muted">{i.reference}</Mono><PriorityBadge priority={i.priority} /><StatusPill status={i.status} /></>} title={i.title}
        actions={<>
          {can("reports:export") && <><DownloadButton path={`/reports${base}.csv`} variant="ghost" icon={<FileDown className="size-4" aria-hidden />}>CSV</DownloadButton><DownloadButton path={`/reports${base}.pdf`} icon={<FileDown className="size-4" aria-hidden />}>PDF report</DownloadButton></>}
          {write && live && <Button variant="primary" onClick={() => setDialog("resolve")}><CheckCheck className="size-4" aria-hidden />Resolve</Button>}
          {write && i.status === "resolved" && <><Button loading={patch.isPending} onClick={() => patch.mutate({ status: "investigating" })}><RotateCcw className="size-4" aria-hidden />Reopen</Button><Button onClick={() => setDialog("close")}>Close permanently</Button></>}
        </>} />
      <div className="grid items-start gap-4 lg:grid-cols-12">
        <div className="min-w-0 lg:col-span-8">
          <Tabs label="Investigation sections" value={url.get("tab") || "overview"} onChange={(v) => url.set({ tab: v === "overview" ? undefined : v })} tabs={[
            { value: "overview", label: "Overview", content: <div className="grid gap-4">
              {i.resolution && <Card title={`Resolved: ${label(i.resolution)}`}><p className="max-w-[75ch] whitespace-pre-wrap">{i.resolution_summary}</p></Card>}
              <Card title="Description" actions={write && live && <Button size="sm" variant="ghost" onClick={() => { setEdit({ title: i.title, description: i.description, priority: i.priority }); setDialog("edit"); }}>Edit</Button>}>{i.description ? <p className="max-w-[75ch] whitespace-pre-wrap">{i.description}</p> : <p className="text-muted">No description yet.</p>}</Card>
              <Notes i={i} canWrite={write && live} />
            </div> },
            { value: "timeline", label: "Timeline", content: <Card title="Timeline" description="Customer activity and analyst actions, oldest first"><Timeline id={i.id} /></Card> },
            { value: "alerts", label: `Alerts (${i.alerts.length})`, content: <Card title="Linked alerts" actions={write && live && <Button size="sm" onClick={() => setDialog("link")}><Plus className="size-4" aria-hidden />Link alerts</Button>} flush><LinkedAlerts alerts={i.alerts} /></Card> },
            ...(can("evidence:read") ? [{ value: "evidence", label: `Evidence (${i.evidence.length})`, content: <Card title="Evidence" description="Each file is hashed with SHA-256 on upload and checked again on every download" flush>{can("evidence:write") && live && <div className="px-5 pb-5"><EvidenceUpload incidentId={i.id} /></div>}<EvidenceList items={i.evidence} /></Card> }] : []),
          ]} />
        </div>
        <Card title="Handling" className="lg:col-span-4">
          <div className="space-y-4">
            {write && live ? <>
              <div><p className="mb-1.5 text-meta font-medium">Assigned to</p><AssigneeSelect kind="incidents" id={i.id} value={i.assignee?.id ?? null} /></div>
              <Field label="Status">{(p) => <Select {...p} value={i.status} disabled={patch.isPending} onChange={(e) => patch.mutate({ status: e.target.value })} options={next.map((v) => ({ value: v, label: label(v) }))} />}</Field>
              <Field label="Priority">{(p) => <Select {...p} value={i.priority} disabled={patch.isPending} onChange={(e) => patch.mutate({ priority: e.target.value })} options={PRIORITIES} />}</Field>
            </> : <Facts columns={1} items={[["Assigned to", <Person key="p" user={i.assignee} />]]} />}
            <Facts columns={1} items={[["Opened by", i.creator?.full_name], ["Opened", <Time key="o" iso={i.created_at} full />], ["Last updated", <Time key="u" iso={i.updated_at} full />], ...(i.resolved_at ? [["Resolved", <Time key="r" iso={i.resolved_at} full />] as [string, React.ReactNode]] : [])]} />
          </div>
        </Card>
      </div>

      <Dialog open={dialog === "resolve"} onOpenChange={(o) => !o && done()} title={`Resolve ${i.reference}`} description="Linked alerts are resolved with the same outcome.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); resolve.mutate(undefined); }}>
          <Field label="Outcome">{(p) => <Select {...p} value={res.resolution} onChange={(e) => setRes({ ...res, resolution: e.target.value })} options={RESOLUTIONS} />}</Field>
          <Field label="Summary" hint="At least 10 characters. This appears in the report.">{(p) => <Textarea {...p} required minLength={10} maxLength={10000} value={res.summary} onChange={(e) => setRes({ ...res, summary: e.target.value })} />}</Field>
          <DialogActions><Button onClick={done}>Cancel</Button><Button type="submit" variant="primary" loading={resolve.isPending}>Resolve investigation</Button></DialogActions>
        </form>
      </Dialog>
      <Dialog open={dialog === "edit"} onOpenChange={(o) => !o && done()} title="Edit details">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); patch.mutate({ title: edit.title, description: edit.description }); }}>
          <Field label="Title">{(p) => <Input {...p} required minLength={3} maxLength={200} value={edit.title} onChange={(e) => setEdit({ ...edit, title: e.target.value })} />}</Field>
          <Field label="Description">{(p) => <Textarea {...p} maxLength={10000} className="min-h-40" value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} />}</Field>
          <DialogActions><Button onClick={done}>Cancel</Button><Button type="submit" variant="primary" loading={patch.isPending}>Save changes</Button></DialogActions>
        </form>
      </Dialog>
      <ConfirmDialog open={dialog === "close"} onOpenChange={(o) => !o && done()} title={`Close ${i.reference} permanently?`} description="A closed investigation cannot be reopened or changed. It stays available to read and export." confirm="Close permanently" danger loading={patch.isPending} onConfirm={() => patch.mutate({ status: "closed" })} />
      {dialog === "link" && <LinkDialog i={i} onClose={done} />}
    </>
  );
}

function Notes({ i, canWrite }: { i: IncidentDetail; canWrite: boolean }) {
  const [body, setBody] = useState("");
  const add = useAction(() => api.post(`/incidents/${i.id}/notes`, { body }), { success: "Note added", onSuccess: () => setBody("") });
  return (
    <Card title="Notes" description="Notes cannot be edited or deleted once added">
      {i.notes.length > 0 ? (
        <ol className="space-y-5">{i.notes.map((n) => <li key={n.id} className="flex gap-3"><Avatar name={n.author?.full_name ?? "?"} size="md" /><div className="min-w-0"><p className="text-meta"><span className="font-medium">{n.author?.full_name}</span> <span className="text-muted"><Time iso={n.created_at} /></span></p><p className="mt-1 max-w-[75ch] break-words whitespace-pre-wrap">{n.body}</p></div></li>)}</ol>
      ) : <p className="text-muted">No notes yet.</p>}
      {canWrite && <form className="mt-5 border-t border-line pt-5" onSubmit={(e) => { e.preventDefault(); if (body.trim()) add.mutate(undefined); }}><Field label="Add a note">{(p) => <Textarea {...p} maxLength={10000} placeholder="What did you check, and what did you find?" value={body} onChange={(e) => setBody(e.target.value)} />}</Field><div className="mt-3 flex justify-end"><Button type="submit" variant="primary" disabled={!body.trim()} loading={add.isPending}>Add note</Button></div></form>}
    </Card>
  );
}

const ICONS = { transaction: Landmark, auth_event: KeyRound, action: UserCog };
function Timeline({ id }: { id: string }) {
  const q = useGet<TimelineEntry[]>(`/incidents/${id}/timeline`);
  return (
    <Query q={q}>{(rows) => (
      <ol>{rows.map((t, n) => {
        const Icon = ICONS[t.kind];
        return (
          <li key={n} className="relative flex gap-4 pb-6 last:pb-0 before:absolute before:top-8 before:bottom-0 before:left-4 before:w-px before:bg-line last:before:hidden">
            <span className="flex size-8 shrink-0 items-center justify-center rounded-full border border-line bg-elevated text-muted"><Icon className="size-4" aria-hidden /></span>
            <div className="min-w-0 flex-1 pt-1"><div className="flex flex-wrap items-baseline justify-between gap-x-4"><p className="font-medium">{t.link ? <TextLink to={t.link}>{t.title}</TextLink> : t.title}</p><span className="text-meta text-muted"><Time iso={t.at} /></span></div>{t.detail && <p className="mt-0.5 text-meta break-words text-muted">{t.detail}</p>}{t.actor && <p className="mt-0.5 text-caption text-muted">{t.actor}</p>}</div>
          </li>
        );
      })}</ol>
    )}</Query>
  );
}

function LinkedAlerts({ alerts }: { alerts: Alert[] }) {
  if (!alerts.length) return <EmptyState title="No alerts linked">Link the alerts this investigation covers so their events show up in the timeline and report.</EmptyState>;
  return <ul className="divide-y divide-line border-t border-line">{alerts.map((a) => <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"><div className="min-w-0"><TextLink to={`/alerts/${a.id}`}>{a.reference}: {a.title}</TextLink><p className="mt-1"><RuleCodes codes={a.triggered_rules} max={6} /></p></div><span className="flex items-center gap-3"><Score value={a.risk_score} level={a.severity} /><SeverityBadge level={a.severity} /></span></li>)}</ul>;
}

function LinkDialog({ i, onClose }: { i: IncidentDetail; onClose: () => void }) {
  const [ids, setIds] = useState<string[]>([]);
  const q = useGet<PageOf<Alert>>("/alerts", { status: ["new", "triaged", "in_progress"], page_size: 50 });
  const link = useAction(() => api.post(`/incidents/${i.id}/alerts`, { alert_ids: ids }), { success: "Alerts linked", onSuccess: onClose });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Link alerts" description="Open alerts that are not part of an investigation." wide>
      <Query q={q}>{(d) => d.items.length ? <ul className="max-h-80 divide-y divide-line overflow-y-auto rounded-control border border-line">{d.items.map((a) => <li key={a.id}><label className="flex cursor-pointer items-center gap-3 px-4 py-2.5 hover:bg-elevated"><input type="checkbox" className="size-4 accent-[var(--accent)]" checked={ids.includes(a.id)} onChange={(e) => setIds(e.target.checked ? [...ids, a.id] : ids.filter((x) => x !== a.id))} /><span className="min-w-0 flex-1"><span className="block truncate font-medium">{a.reference}: {a.title}</span><span className="block text-meta text-muted">{a.holder_name}, <Time iso={a.last_seen_at} /></span></span><SeverityBadge level={a.severity} /></label></li>)}</ul> : <EmptyState title="No open alerts to link" />}</Query>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="primary" disabled={!ids.length} loading={link.isPending} onClick={() => link.mutate(undefined)}><FilePlus2 className="size-4" aria-hidden />Link {ids.length || ""} {ids.length === 1 ? "alert" : "alerts"}</Button></DialogActions>
    </Dialog>
  );
}
