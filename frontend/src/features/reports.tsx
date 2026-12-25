import { FileDown } from "lucide-react";
import { useState } from "react";
import { label } from "@/lib/format";
import { RANGES, useGet } from "@/lib/hooks";
import { type AuditRow, type Incident, LEVELS, type PageOf } from "@/lib/types";
import { Card, EmptyState, Field, PageHeader, Query, Select, StatusPill, TextLink } from "@/ui/primitives";
import { DownloadButton, Time } from "./shared";

const LEVEL_OPTIONS = LEVELS.map((l) => ({ value: l, label: label(l.toLowerCase()) })).reverse();
const icon = <FileDown className="size-4" aria-hidden />;
function CsvExport({ title, description, path, param, any }: { title: string; description: string; path: string; param: string; any: string }) {
  const [range, setRange] = useState("30d");
  const [level, setLevel] = useState("");
  const hours = RANGES.find((r) => r.value === range)!.hours;
  const to = new Date(Math.ceil(Date.now() / 60_000) * 60_000);
  return (
    <Card title={title} description={description}><div className="flex flex-wrap items-end gap-3">
      <Field label="Period" className="min-w-40 flex-1">{(p) => <Select {...p} value={range} onChange={(e) => setRange(e.target.value)} options={RANGES} />}</Field>
      <Field label={label(param)} className="min-w-40 flex-1">{(p) => <Select {...p} placeholder={any} value={level} onChange={(e) => setLevel(e.target.value)} options={LEVEL_OPTIONS} />}</Field>
      <DownloadButton path={path} icon={icon} params={{ date_from: new Date(to.getTime() - hours * 3600_000).toISOString(), date_to: to.toISOString(), [param]: level || undefined }}>Export CSV</DownloadButton>
    </div></Card>
  );
}
export default function Reports() {
  const incidents = useGet<PageOf<Incident>>("/incidents", { page_size: 10, sort: "-updated_at" });
  const history = useGet<AuditRow[]>("/reports/history", { limit: 15 });
  return (
    <>
      <PageHeader title="Reports" description="Investigation reports for case files and regulators, and data exports for analysis. Every export is written to the audit log." />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <CsvExport title="Transactions" description="One row per transaction with its risk score" path="/reports/transactions.csv" param="level" any="Any level" />
        <CsvExport title="Alerts" description="One row per alert with its rules, owner and outcome" path="/reports/alerts.csv" param="severity" any="Any severity" />
        <Card title="Investigation reports" description="Alerts, events, notes, evidence hashes, timeline and resolution" flush actions={<TextLink to="/incidents" className="text-meta">All investigations</TextLink>}>
          <Query q={incidents}>{(d) => d.items.length ? <ul className="divide-y divide-line border-t border-line">{d.items.map((i) => <li key={i.id} className="flex flex-wrap items-center gap-3 px-5 py-3"><div className="min-w-48 flex-1"><TextLink to={`/incidents/${i.id}`}>{i.title}</TextLink><p className="mt-0.5 flex items-center gap-2 text-meta text-muted">{i.reference}<StatusPill status={i.status} /></p></div><span className="flex gap-2"><DownloadButton size="sm" variant="ghost" path={`/reports/incidents/${i.id}.csv`}>CSV</DownloadButton><DownloadButton size="sm" path={`/reports/incidents/${i.id}.pdf`} icon={icon}>PDF</DownloadButton></span></li>)}</ul> : <EmptyState title="No investigations to report on">Start one from an alert.</EmptyState>}</Query>
        </Card>
        <Card title="Export history" flush><Query q={history}>{(rows) => rows.length ? <ul className="divide-y divide-line border-t border-line">{rows.map((r) => <li key={r.id} className="flex items-baseline justify-between gap-4 px-5 py-2.5"><div className="min-w-0"><p className="font-medium">{r.details.reference ? String(r.details.reference) : label(String(r.details.report))} <span className="font-normal text-muted uppercase">{String(r.details.format)}</span></p><p className="truncate text-meta text-muted">{r.actor_email}</p></div><span className="shrink-0 text-meta text-muted"><Time iso={r.created_at} /></span></li>)}</ul> : <EmptyState title="Nothing exported yet" />}</Query></Card>
      </div>
    </>
  );
}
