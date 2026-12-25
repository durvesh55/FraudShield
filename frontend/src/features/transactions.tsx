import { ArrowRight, BellRing } from "lucide-react";
import { Link, useParams } from "react-router";
import { useAuth } from "@/app/auth";
import { count, dateOnly, label, money } from "@/lib/format";
import { RANGES, useGet, useList, useRange } from "@/lib/hooks";
import { type AccountHistory, LEVELS, type Transaction, type TransactionDetail } from "@/lib/types";
import { Badge, Card, CardSkeleton, EmptyState, Facts, Mono, PageHeader, Query, Score, SeverityBadge, StatusPill, TextLink } from "@/ui/primitives";
import { ClearFilters, type Column, DataTable, FilterBar, FilterCheckbox, FilterSelect, NoResults, SearchBox, useUrlState } from "@/ui/table";
import { AuthEventList, RunSimulator, ScoreComposition, Tags, Time } from "./shared";

export const txnColumns: Column<Transaction>[] = [
  { key: "who", header: "Customer", sort: "holder_name", cell: (t) => <span className="block min-w-36"><TextLink to={`/transactions/${t.id}`} className="block">{t.holder_name}</TextLink><Mono className="text-muted">{t.account_ref}</Mono></span> },
  { key: "to", header: "Beneficiary", from: "md", cell: (t) => t.beneficiary_name ?? <span className="text-muted">None</span> },
  { key: "amount", header: "Amount", sort: "amount", align: "right", cell: (t) => <span className="font-medium whitespace-nowrap">{money(t.amount, t.currency)}</span> },
  { key: "channel", header: "Channel", from: "xl", cell: (t) => (t.channel === "upi" || t.channel === "atm" || t.channel === "api" ? t.channel.toUpperCase() : label(t.channel)) },
  { key: "status", header: "Status", from: "lg", cell: (t) => <StatusPill status={t.status} /> },
  { key: "score", header: "Risk score", sort: "risk_score", cell: (t) => <Score value={t.risk_score} level={t.risk_level} /> },
  { key: "level", header: "Level", from: "sm", cell: (t) => t.risk_level && <SeverityBadge level={t.risk_level} /> },
  { key: "at", header: "Time", sort: "occurred_at", from: "sm", cell: (t) => <Time iso={t.occurred_at} /> },
  { key: "tag", header: <span className="sr-only">Source</span>, from: "xl", cell: (t) => <Tags simulated={t.is_simulated} /> },
];
const LEVEL_OPTIONS = LEVELS.map((l) => ({ value: l, label: label(l.toLowerCase()) })).reverse();
const FILTERS = ["q", "level", "status", "channel", "range", "suspicious", "account"];

export function Transactions() {
  const url = useUrlState();
  const range = useRange("30d");
  const account = url.get("account");
  const q = useList<Transaction>("/transactions", {
    ...(url.get("range") ? range.params : {}), q: url.get("q"), level: url.get("level"), status: url.get("status"), channel: url.get("channel"),
    suspicious: url.get("suspicious") === "true", account_id: account, sort: url.get("sort") || "-occurred_at", page: url.page,
  });
  return (
    <>
      <PageHeader title="Transactions" description="Every monitored transaction with its risk score. Open one to see why it was scored that way." />
      {account && <AccountSummary id={account} />}
      <Card flush>
        <FilterBar>
          <SearchBox url={url} placeholder="Search customer, account or event ID" />
          <FilterSelect url={url} name="range" label="Any time" options={RANGES} />
          <FilterSelect url={url} name="level" label="Any risk level" options={LEVEL_OPTIONS} />
          <FilterSelect url={url} name="channel" label="Any channel" options={["mobile", "web", "upi", "branch", "atm", "api"].map((v) => ({ value: v, label: label(v) }))} />
          <FilterSelect url={url} name="status" label="Any status" options={["completed", "pending", "failed", "reversed"].map((v) => ({ value: v, label: label(v) }))} />
          <FilterCheckbox url={url} name="suspicious" label="Suspicious only" />
          <ClearFilters url={url} names={FILTERS} />
        </FilterBar>
        <DataTable q={q} columns={txnColumns} label="Transactions" url={url} defaultSort="-occurred_at" empty={<NoResults url={url} names={FILTERS} title="No transactions yet" action={<RunSimulator />}>Send events to the ingestion API, or run a simulation to see how scoring works.</NoResults>} />
      </Card>
    </>
  );
}

function AccountSummary({ id }: { id: string }) {
  const q = useGet<AccountHistory>(`/transactions/accounts/${id}/history`, { limit: 6 });
  return (
    <div className="mb-4"><Query q={q}>{({ account: a, beneficiaries, auth_events }) => (
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title={a.holder_name} description={<><Mono>{a.account_ref}</Mono>, {a.account_type} account in {a.branch_city}</>}>
          <Facts items={[["Account number", <Mono key="n">{a.account_number_masked}</Mono>], ["Customer since", dateOnly(a.opened_at)], ...baseline(a.baseline)]} />
        </Card>
        <Card title="Beneficiaries">{beneficiaries.length ? <ul className="divide-y divide-line">{beneficiaries.slice(0, 5).map((b) => <li key={b.id} className="flex justify-between gap-3 py-2"><span className="min-w-0 truncate">{b.name}</span><span className="shrink-0 text-muted">{dateOnly(b.added_at)}</span></li>)}</ul> : <p className="text-muted">No beneficiaries on this account.</p>}</Card>
        <Card title="Recent authentication">{auth_events.length ? <AuthEventList events={auth_events.slice(0, 4)} /> : <p className="text-muted">No authentication events recorded.</p>}</Card>
      </div>
    )}</Query></div>
  );
}
function baseline(b: TransactionDetail["account"]["baseline"]): [string, string][] {
  if (!b.sample_size) return [["Usual behaviour", "Not enough history yet"]];
  const h = (n = 0) => `${String(n).padStart(2, "0")}:00`;
  return [["Average transaction", money(b.avg_amount ?? 0, "INR", 0)], ["Usual hours", `${h(b.active_start)} to ${h((b.active_end ?? 23) + 1)}`]];
}

export function TransactionPage() {
  const { id = "" } = useParams();
  const { can } = useAuth();
  const q = useGet<TransactionDetail>(`/transactions/${id}`);
  return (
    <Query q={q} skeleton={<><CardSkeleton className="mb-4" lines={2} /><CardSkeleton lines={8} /></>}>
      {(t) => (
        <>
          <PageHeader meta={<><StatusPill status={t.status} /><Tags simulated={t.is_simulated} />{t.scenario && <Badge>{label(t.scenario)}</Badge>}</>}
            title={<span className="num">{money(t.amount, t.currency)}</span>}
            description={<span className="inline-flex flex-wrap items-center gap-2">{t.holder_name}<ArrowRight className="size-4" aria-label="to" />{t.beneficiary_name ?? "no beneficiary"}<span>on <Time iso={t.occurred_at} full /></span></span>} />
          <div className="grid items-start gap-4 lg:grid-cols-12">
            <Card title="Why this score" description="A triage indicator, not a probability of fraud" className="lg:col-span-7">
              {t.assessment ? <ScoreComposition a={t.assessment} /> : <EmptyState title="This transaction was not scored" />}
            </Card>
            <div className="grid gap-4 lg:col-span-5">
              {t.alerts.length > 0 && (
                <Card title="Related alerts">
                  <ul className="space-y-2">{t.alerts.map((a) => <li key={a.id}><Link to={`/alerts/${a.id}`} className="flex items-center gap-3 rounded-control border border-line bg-elevated px-3 py-2.5 transition-colors hover:border-control"><BellRing className="size-4 shrink-0 text-muted" aria-hidden /><span className="min-w-0 flex-1 font-medium">{a.title}<Mono className="block font-normal text-muted">{a.reference}</Mono></span><SeverityBadge level={a.severity} /></Link></li>)}</ul>
                </Card>
              )}
              <Card title="Transaction"><Facts items={[["Event ID", <Mono key="e">{t.external_event_id}</Mono>], ["Type", label(t.txn_type)], ["Channel", label(t.channel)], ["Description", t.description], ["Device", t.device_id && <Mono>{t.device_id}</Mono>], ["IP address", t.ip_address && <Mono>{t.ip_address}</Mono>], ["Location", t.location_city]]} /></Card>
              <Card title="Beneficiary">{t.beneficiary ? <Facts items={[["Name", t.beneficiary.name], ["Bank", t.beneficiary.bank_name], ["IFSC", <Mono key="i">{t.beneficiary.ifsc}</Mono>], ["Account", <Mono key="a">{t.beneficiary.account_number_masked}</Mono>], ["Added", <Time key="t" iso={t.beneficiary.added_at} full />]]} /> : <p className="text-muted">No beneficiary was recorded for this transaction.</p>}</Card>
            </div>
            <Card title="Customer" className="lg:col-span-5" actions={<TextLink className="text-meta" to={`/transactions?account=${t.account_id}`}>Full history</TextLink>}>
              <Facts items={[["Name", t.account.holder_name], ["Account", <Mono key="a">{t.account_ref}</Mono>], ["Type", label(t.account.account_type)], ["Branch", t.account.branch_city], ...baseline(t.account.baseline)]} />
              {!!t.account.baseline.sample_size && <p className="mt-4 text-caption text-muted">Usual behaviour is based on {count(t.account.baseline.sample_size)} recent transactions.</p>}
            </Card>
            {can("auth_events:read") && <Card title="Authentication in the previous 24 hours" className="lg:col-span-7">{t.recent_auth_events.length ? <AuthEventList events={t.recent_auth_events} /> : <p className="text-muted">No sign-ins or OTP checks were recorded before this transaction.</p>}</Card>}
          </div>
        </>
      )}
    </Query>
  );
}
