import { FlaskConical, Upload } from "lucide-react";
import { useRef } from "react";
import { api } from "@/lib/api";
import { count } from "@/lib/format";
import { useAction, useGet } from "@/lib/hooks";
import type { Account, PageOf } from "@/lib/types";
import { useToast } from "@/ui/overlays";
import { Button, Card, TextLink } from "@/ui/primitives";

/** Events are accepted only for accounts registered here, so a new organization starts with this. */
export function AccountsCard() {
  const accounts = useGet<PageOf<Account>>("/transactions/accounts", { page_size: 200 });
  const file = useRef<HTMLInputElement>(null);
  const toast = useToast();
  const load = useAction((csv: string) => api.post<{ added: number; already_present: number }>("/organizations/accounts/import", { csv }), { success: (r) => `${count(r.added)} accounts added${r.already_present ? `, ${count(r.already_present)} already there` : ""}` });
  const samples = useAction(() => api.post("/organizations/accounts/samples"), { success: "Sample accounts added. Try them in the simulator." });
  const total = accounts.data?.total ?? 0;
  const hasSamples = accounts.data?.items.some((a) => a.is_simulated);
  return (
    <Card title="Customer accounts" className="lg:col-span-8" description={accounts.data ? (total ? `${count(total)} registered. Events for any other account are refused.` : "None yet. FraudShield accepts events only for accounts registered here.") : undefined}>
      <p className="max-w-[70ch] text-muted">Import a CSV with the columns <span className="font-mono text-meta text-ink">account_ref</span>, <span className="font-mono text-meta text-ink">holder_name</span> and <span className="font-mono text-meta text-ink">last4</span>. You may add <span className="font-mono text-meta text-ink">account_type</span>, <span className="font-mono text-meta text-ink">branch_city</span> and <span className="font-mono text-meta text-ink">opened_at</span>. Never include full account numbers.</p>
      <input ref={file} type="file" accept=".csv,text/csv" aria-label="Accounts CSV file" className="sr-only" tabIndex={-1} onChange={(e) => {
        const f = e.target.files?.[0];
        e.target.value = "";
        if (!f) return;
        if (f.size > 1_400_000) { toast.error(new Error("The file is larger than 1.4 MB. Split it and import each part.")); return; }
        void f.text().then((t) => load.mutate(t));
      }} />
      <div className="mt-5 flex flex-wrap items-center justify-end gap-2">
        {hasSamples ? <TextLink to="/simulator" className="mr-auto">Open the simulator</TextLink> : accounts.data && <Button loading={samples.isPending} onClick={() => samples.mutate(undefined)}>{!samples.isPending && <FlaskConical className="size-4" aria-hidden />}Add sample accounts</Button>}
        <Button variant="primary" loading={load.isPending} onClick={() => file.current?.click()}>{!load.isPending && <Upload className="size-4" aria-hidden />}Import CSV</Button>
      </div>
    </Card>
  );
}
