import { ShieldCheck, ShieldX } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { count, label } from "@/lib/format";
import { RANGES, useList, useRange } from "@/lib/hooks";
import type { AuditRow } from "@/lib/types";
import { Dialog, useToast } from "@/ui/overlays";
import { Button, Card, Facts, Mono, PageHeader, TextLink } from "@/ui/primitives";
import { ClearFilters, type Column, DataTable, FilterBar, FilterSelect, NoResults, SearchBox, useUrlState } from "@/ui/table";
import { Time } from "./shared";

const CATEGORIES = [["auth", "Sign-in and sessions"], ["user", "Users"], ["organization", "Organization"], ["accounts", "Customer accounts"], ["api_key", "API keys"], ["rule", "Detection rules"], ["weights", "Scoring weights"], ["model", "Models"], ["alert", "Alerts"], ["incident", "Investigations"], ["evidence", "Evidence"], ["report", "Reports"], ["simulator", "Simulator"], ["transaction", "Transaction views"]].map(([value, l]) => ({ value: value!, label: l! }));
const FILTERS = ["q", "category", "range"];
function target(r: AuditRow) {
  const text = (r.details.reference as string) ?? (r.details.email as string) ?? (r.target_type === "api_key" ? (r.details.name as string) : undefined) ?? (r.target_type === "detection_rule" ? r.target_id : null);
  const path = r.target_type === "alert" ? "/alerts/" : r.target_type === "incident" ? "/incidents/" : r.target_type === "transaction" ? "/transactions/" : null;
  if (path) return <TextLink to={`${path}${r.target_id}`}>{text ?? label(r.target_type!)}</TextLink>;
  return text ?? (r.target_type ? label(r.target_type) : <span className="text-muted">–</span>);
}

const WORDS: [RegExp, string][] = [[/^auth\.login$/, "Signed in"], [/^auth\.logout$/, "Signed out"], [/^auth\./, "Sign-in "], [/^incident\./, "Investigation "], [/^api_key\./, "API key "]];
const action = (a: string) => { const w = WORDS.find(([r]) => r.test(a)); return w ? label(a.replace(w[0], w[1])) : label(a); };

export default function AuditLogs() {
  const url = useUrlState();
  const range = useRange("90d");
  const toast = useToast();
  const [open, setOpen] = useState<AuditRow | null>(null);
  const [chain, setChain] = useState<{ valid: boolean; checked: number; broken_at: string | null; head_hash: string | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const q = useList<AuditRow>("/audit-logs", { ...(url.get("range") ? range.params : {}), q: url.get("q"), category: url.get("category"), page: url.page, page_size: 50 });
  const columns: Column<AuditRow>[] = [
    { key: "at", header: "Time", cell: (r) => <Time iso={r.created_at} /> },
    { key: "who", header: "Who", from: "sm", cell: (r) => <span className="break-all">{r.actor_email ?? "System"}</span> },
    { key: "what", header: "Action", cell: (r) => <button type="button" className="text-left font-medium text-accent-text underline-offset-4 hover:underline" onClick={() => setOpen(r)}>{action(r.action)}</button> },
    { key: "target", header: "Target", from: "md", cell: target },
    { key: "ip", header: "IP address", from: "lg", cell: (r) => <Mono>{r.ip_address ?? "–"}</Mono> },
    { key: "hash", header: "Entry hash", from: "xl", cell: (r) => <Mono className="text-muted">{r.hash.slice(0, 16)}</Mono> },
  ];
  return (
    <>
      <PageHeader title="Audit Logs" description="Who did what, and when. Entries cannot be edited or deleted, and each one is chained to the one before it."
        actions={<Button loading={busy} onClick={() => { setBusy(true); api.get<NonNullable<typeof chain>>("/audit-logs/verify-chain").then(setChain, (e) => toast.error(e)).finally(() => setBusy(false)); }}>{!busy && <ShieldCheck className="size-4" aria-hidden />}Verify integrity</Button>} />
      {chain && <div role="status" className={`mb-4 flex gap-3 rounded-card border px-5 py-4 ${chain.valid ? "border-success/40 bg-success/10" : "border-critical/40 bg-critical/10"}`}>{chain.valid ? <ShieldCheck className="mt-0.5 size-5 shrink-0 text-success-text" aria-hidden /> : <ShieldX className="mt-0.5 size-5 shrink-0 text-critical-text" aria-hidden />}<div className="min-w-0"><p className="font-medium">{chain.valid ? `All ${count(chain.checked)} entries are intact` : `The chain is broken after ${count(chain.checked)} entries`}</p><p className="mt-0.5 text-meta text-muted">{chain.valid ? <>Latest hash <Mono>{chain.head_hash}</Mono>. Store it outside this system to detect removal of recent entries.</> : <>First altered entry: <Mono>{chain.broken_at}</Mono></>}</p></div></div>}
      <Card flush>
        <FilterBar><SearchBox url={url} placeholder="Search action, person or reference" /><FilterSelect url={url} name="category" label="Any category" options={CATEGORIES} /><FilterSelect url={url} name="range" label="Any time" options={RANGES} /><ClearFilters url={url} names={FILTERS} /></FilterBar>
        <DataTable q={q} columns={columns} label="Audit log" url={url} empty={<NoResults url={url} names={FILTERS} title="No entries yet">Actions are recorded here automatically.</NoResults>} />
      </Card>
      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)} title={open ? action(open.action) : ""} wide>
        {open && <div className="space-y-5"><Facts items={[["Time", <Time key="t" iso={open.created_at} full />], ["Who", open.actor_email ?? "System"], ["IP address", open.ip_address && <Mono>{open.ip_address}</Mono>], ["Browser", open.user_agent], ["Entry", <span key="s" className="num">#{open.seq}</span>], ["Hash", <Mono key="h">{open.hash}</Mono>]]} />{Object.keys(open.details).length > 0 && <div><p className="mb-1.5 text-caption text-muted">Details</p><pre className="overflow-x-auto rounded-control bg-bg p-4 font-mono text-caption whitespace-pre-wrap" tabIndex={0}>{JSON.stringify(open.details, null, 2)}</pre></div>}</div>}
      </Dialog>
    </>
  );
}
