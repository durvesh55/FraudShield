import { Copy, KeyRound } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { dateOnly } from "@/lib/format";
import { useAction, useGet } from "@/lib/hooks";
import type { ApiKey } from "@/lib/types";
import { ConfirmDialog, Dialog, DialogActions, useToast } from "@/ui/overlays";
import { Badge, Button, Card, Field, Input, Select } from "@/ui/primitives";
import { Time } from "./shared";

const LIFETIMES = [{ value: "90", label: "90 days" }, { value: "365", label: "1 year" }, { value: "", label: "Never" }];

function CreateKey({ onCreated, onClose }: { onCreated: (key: string) => void; onClose: () => void }) {
  const [v, setV] = useState({ name: "", days: "365" });
  const create = useAction(() => api.post<{ key: string }>("/organizations/api-keys", { name: v.name, expires_in_days: v.days ? Number(v.days) : null }), { onSuccess: (r) => onCreated(r.key) });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Create API key" description="Use one key for each system, so you can revoke it without stopping the others.">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate(undefined); }}>
        <Field label="Name" hint="The system that will use it">{(p) => <Input {...p} required minLength={2} maxLength={80} autoComplete="off" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} />}</Field>
        <Field label="Expires after">{(p) => <Select {...p} options={LIFETIMES} value={v.days} onChange={(e) => setV({ ...v, days: e.target.value })} />}</Field>
        <DialogActions><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" loading={create.isPending} disabled={v.name.trim().length < 2}>Create key</Button></DialogActions>
      </form>
    </Dialog>
  );
}

export function ApiKeysCard() {
  const q = useGet<ApiKey[]>("/organizations/api-keys");
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [secret, setSecret] = useState<string | null>(null);
  const [target, setTarget] = useState<ApiKey | null>(null);
  const revoke = useAction((id: string) => api.delete(`/organizations/api-keys/${id}`), { success: "API key revoked", onSuccess: () => setTarget(null) });
  return (
    <Card title="API keys" className="lg:col-span-8" flush description="For systems that send events. A key can only send events; it cannot read data or sign in." actions={<Button onClick={() => setAdding(true)}><KeyRound className="size-4" aria-hidden />Create key</Button>}>
      {q.data && (q.data.length ? <ul className="divide-y divide-line border-t border-line">{q.data.map((k) => {
        const expired = !!k.expires_at && new Date(k.expires_at) <= new Date();
        return (
          <li key={k.id} className="flex flex-wrap items-center gap-x-4 gap-y-3 px-5 py-3.5">
            <div className="min-w-44 flex-1"><p className="font-medium break-words">{k.name}</p><p className="text-meta text-muted">Ends in <span className="font-mono text-ink">{k.last4}</span>, created {dateOnly(k.created_at)}{k.expires_at && !expired && <>, expires {dateOnly(k.expires_at)}</>}</p></div>
            <p className="text-meta text-muted">{k.last_used_at ? <>Used <Time iso={k.last_used_at} ago />{k.last_used_ip && <> from {k.last_used_ip}</>}</> : "Never used"}</p>
            {expired && <Badge tone="warning">Expired</Badge>}
            <Button size="sm" variant="ghost" aria-label={`Revoke ${k.name}`} onClick={() => setTarget(k)}>Revoke</Button>
          </li>);
      })}</ul> : <p className="border-t border-line px-5 py-4 text-muted">No keys yet.</p>)}
      {adding && <CreateKey onClose={() => setAdding(false)} onCreated={(key) => { setAdding(false); setSecret(key); }} />}
      {secret && <Dialog open onOpenChange={(o) => !o && setSecret(null)} title="Copy your API key" description="This is the only time it is shown. Store it where the sending system keeps its secrets.">
        <p data-testid="api-key" className="rounded-control bg-elevated p-4 font-mono text-meta break-all select-all">{secret}</p>
        <p className="mt-3 text-meta text-muted">Send it with every request in this header: <span className="font-mono text-ink">Authorization: Bearer</span> followed by the key.</p>
        <DialogActions><Button onClick={() => { navigator.clipboard.writeText(secret).then(() => toast.success("Key copied"), (e) => toast.error(e)); }}><Copy className="size-4" aria-hidden />Copy</Button><Button variant="primary" onClick={() => setSecret(null)}>I have saved it</Button></DialogActions>
      </Dialog>}
      <ConfirmDialog open={!!target} onOpenChange={(o) => !o && setTarget(null)} title={`Revoke ${target?.name}?`} description="The system using it can no longer send events. This cannot be undone." confirm="Revoke" danger loading={revoke.isPending} onConfirm={() => target && revoke.mutate(target.id)} />
    </Card>
  );
}
