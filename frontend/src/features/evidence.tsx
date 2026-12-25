import { Download, FileText, ShieldCheck, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api, download } from "@/lib/api";
import { bytes } from "@/lib/format";
import { useAction, useList } from "@/lib/hooks";
import type { Evidence as Item } from "@/lib/types";
import { Button, Card, cx, EmptyState, Field, IconButton, Input, Mono, PageHeader, StatusPill, TextLink } from "@/ui/primitives";
import { ClearFilters, type Column, DataTable, FilterBar, FilterSelect, NoResults, SearchBox, useUrlState } from "@/ui/table";
import { Time } from "./shared";

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.csv,.txt,.json,.eml,.log";

export function EvidenceUpload({ incidentId }: { incidentId: string }) {
  const [file, setFile] = useState<File | null>(null);
  const [description, setDescription] = useState("");
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const clear = () => { setFile(null); setDescription(""); if (input.current) input.current.value = ""; };
  const upload = useAction(() => {
    const f = new FormData();
    f.set("incident_id", incidentId); f.set("description", description); f.set("file", file!);
    return api.upload<Item>("/evidence", f);
  }, { success: (e) => `${e.original_filename} uploaded and hashed`, onSuccess: clear });
  return (
    <div>
      <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); setFile(e.dataTransfer.files[0] ?? null); }}
        className={cx("flex cursor-pointer flex-col items-center rounded-control border border-dashed px-4 py-6 text-center transition-colors focus-within:outline-2 focus-within:outline-accent", over ? "border-accent bg-accent/5" : "border-control hover:border-muted")}>
        <Upload className="mb-2 size-5 text-muted" aria-hidden />
        <span className="font-medium">{file ? file.name : "Choose a file or drop it here"}</span>
        <span className="mt-0.5 text-meta text-muted">{file ? bytes(file.size) : "PDF, PNG, JPG, CSV, TXT, JSON, EML or LOG, up to 25 MB"}</span>
        <input ref={input} type="file" accept={ACCEPT} className="sr-only" aria-label="Evidence file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      {file && <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); upload.mutate(undefined); }}><Field label="Description" className="min-w-52 flex-1">{(p) => <Input {...p} maxLength={500} placeholder="What does this file show?" value={description} onChange={(e) => setDescription(e.target.value)} />}</Field><Button onClick={clear}>Remove</Button><Button type="submit" variant="primary" loading={upload.isPending}>Upload evidence</Button></form>}
    </div>
  );
}

function Actions({ e }: { e: Item }) {
  const verify = useAction(() => api.post<Item>(`/evidence/${e.id}/verify`), { success: (r) => (r.verification_status === "verified" ? "Hash matches. The file is unchanged." : `Integrity problem: ${r.verification_status}`) });
  const get = useAction(() => download(`/evidence/${e.id}/download`), { success: "Integrity checked, download started" });
  return <span className="flex justify-end"><IconButton label={`Verify ${e.original_filename}`} disabled={verify.isPending} onClick={() => verify.mutate(undefined)}><ShieldCheck className="size-4" aria-hidden /></IconButton><IconButton label={`Download ${e.original_filename}`} disabled={get.isPending} onClick={() => get.mutate(undefined)}><Download className="size-4" aria-hidden /></IconButton></span>;
}

export function EvidenceList({ items }: { items: Item[] }) {
  if (!items.length) return <EmptyState title="No evidence yet">Statements, screenshots and logs added here are included in the report by name and hash.</EmptyState>;
  return (
    <ul className="divide-y divide-line border-t border-line">{items.map((e) => (
      <li key={e.id} className="flex items-start gap-3 px-5 py-3.5"><FileText className="mt-1 size-4 shrink-0 text-muted" aria-hidden />
        <div className="min-w-0 flex-1"><p className="flex flex-wrap items-center gap-2"><span className="font-medium break-all">{e.original_filename}</span><StatusPill status={e.verification_status} /></p>{e.description && <p className="mt-0.5">{e.description}</p>}<p className="mt-1 text-meta text-muted">{bytes(e.size_bytes)}, added by {e.uploader?.full_name} <Time iso={e.created_at} /></p><Mono className="mt-1 block text-muted">{e.sha256}</Mono></div>
        <Actions e={e} /></li>))}</ul>
  );
}

const FILTERS = ["q", "status"];
const columns: Column<Item>[] = [
  { key: "f", header: "File", sort: "original_filename", cell: (e) => <span className="block min-w-40"><span className="block font-medium break-all">{e.original_filename}</span><span className="text-muted">{e.description}</span></span> },
  { key: "i", header: "Investigation", cell: (e) => <TextLink to={`/incidents/${e.incident_id}?tab=evidence`}>{e.incident_reference}</TextLink> },
  { key: "h", header: "SHA-256", from: "lg", className: "max-w-60", cell: (e) => <Mono className="text-muted">{e.sha256}</Mono> },
  { key: "s", header: "Size", sort: "size_bytes", align: "right", from: "md", cell: (e) => bytes(e.size_bytes) },
  { key: "v", header: "Integrity", cell: (e) => <StatusPill status={e.verification_status} /> },
  { key: "l", header: "Last checked", from: "xl", cell: (e) => e.last_verified_at && <Time iso={e.last_verified_at} /> },
  { key: "u", header: "Uploaded", sort: "created_at", from: "sm", cell: (e) => <>{e.uploader?.full_name}<span className="block text-muted"><Time iso={e.created_at} /></span></> },
  { key: "a", header: <span className="sr-only">Actions</span>, cell: (e) => <Actions e={e} /> },
];
export default function Evidence() {
  const url = useUrlState();
  const q = useList<Item>("/evidence", { q: url.get("q"), status: url.get("status"), sort: url.get("sort") || "-created_at", page: url.page });
  return (
    <>
      <PageHeader title="Evidence" description="Every file attached to an investigation. Files are private, and each download is integrity-checked and written to the audit log." />
      <Card flush>
        <FilterBar><SearchBox url={url} placeholder="Search file name or full SHA-256" /><FilterSelect url={url} name="status" label="Any integrity status" options={[{ value: "verified", label: "Verified" }, { value: "mismatch", label: "Mismatch" }, { value: "missing", label: "Missing" }]} /><ClearFilters url={url} names={FILTERS} /></FilterBar>
        <DataTable q={q} columns={columns} label="Evidence" url={url} defaultSort="-created_at" empty={<NoResults url={url} names={FILTERS} title="No evidence yet">Upload files from the Evidence tab of an investigation.</NoResults>} />
      </Card>
    </>
  );
}
