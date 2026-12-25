import { Columns, TrendChart } from "@/charts/charts";
import { bucketLabel, count, label, percent } from "@/lib/format";
import { useGet, useList, useRange } from "@/lib/hooks";
import type { AuthEvent, AuthStats, SuspiciousSession } from "@/lib/types";
import { Badge, Card, CardSkeleton, EmptyState, ErrorState, Mono, PageHeader, Query, Score, StatusPill, TextLink } from "@/ui/primitives";
import { ClearFilters, type Column, DataTable, FilterBar, FilterSelect, NoResults, SearchBox, useUrlState } from "@/ui/table";
import { RangeSelect, RunSimulator, Tags, Time } from "./shared";

const columns: Column<AuthEvent>[] = [
  { key: "who", header: "Customer", sort: "holder_name", cell: (e) => <><TextLink to={`/transactions?account=${e.account_id}`} className="block">{e.holder_name}</TextLink><Mono className="text-muted">{e.account_ref}</Mono></> },
  { key: "type", header: "Event", cell: (e) => label(e.event_type) },
  { key: "outcome", header: "Outcome", cell: (e) => <StatusPill status={e.outcome} /> },
  { key: "ip", header: "IP address", from: "md", cell: (e) => <Mono>{e.ip_address ?? "–"}</Mono> },
  { key: "device", header: "Device", from: "xl", cell: (e) => <Mono>{e.device_id ?? "–"}</Mono> },
  { key: "score", header: "Risk score", sort: "risk_score", from: "sm", cell: (e) => <Score value={e.risk_score} level={e.risk_level} /> },
  { key: "at", header: "Time", sort: "occurred_at", from: "sm", cell: (e) => <Time iso={e.occurred_at} /> },
  { key: "tag", header: <span className="sr-only">Source</span>, from: "xl", cell: (e) => <Tags simulated={e.is_simulated} /> },
];
const FILTERS = ["q", "type", "outcome"];
const sessionScore = (n: number) => (n >= 80 ? "CRITICAL" : n >= 60 ? "HIGH" : n >= 30 ? "MEDIUM" : "LOW");

export default function Authentication() {
  const url = useUrlState();
  const range = useRange();
  const stats = useGet<AuthStats>("/auth-events/stats", range.params);
  const sessions = useGet<SuspiciousSession[]>("/auth-events/sessions/suspicious", { ...range.params, limit: 8 });
  const q = useList<AuthEvent>("/auth-events", { ...range.params, q: url.get("q"), event_type: url.get("type"), outcome: url.get("outcome"), sort: url.get("sort") || "-occurred_at", page: url.page });
  return (
    <>
      <PageHeader title="Authentication" description="Sign-ins, OTP outcomes and device changes across customer accounts. OTP values are never received or stored." actions={<RangeSelect range={range} />} />
      <Query q={stats} skeleton={<div className="grid gap-4 lg:grid-cols-2"><CardSkeleton lines={7} /><CardSkeleton lines={7} /></div>}>
        {(s) => {
          const t = s.totals;
          const facts: [string, number, string][] = [
            ["Successful logins", t.login_success, ""], ["Failed logins", t.login_failure, `${percent(t.login_success + t.login_failure ? t.login_failure / (t.login_success + t.login_failure) : null, 1)} of attempts`],
            ["Failed OTP checks", t.otp_failure, `${percent(t.otp_success + t.otp_failure ? t.otp_failure / (t.otp_success + t.otp_failure) : null, 1)} of ${count(t.otp_success + t.otp_failure)} checks`],
            ["Unrecognised access", t.unrecognised_access, "New device or network"], ["Password resets", t.password_resets, ""], ["Device changes", t.device_changes, ""]];
          return (
            <div className="grid gap-4 lg:grid-cols-12">
              <section aria-label="Totals" className="panel lg:col-span-12">
                <dl className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6">{facts.map(([k, v, note]) => <div key={k} className="px-5 py-4"><dt className="text-meta text-muted">{k}</dt><dd className="num mt-1 text-[1.375rem] font-semibold">{count(v)}</dd><dd className="text-caption text-muted">{note}</dd></div>)}</dl>
              </section>
              <Card title="Login outcomes" description={`Per ${s.range.bucket}`} className="lg:col-span-7"><TrendChart label="Login outcomes over time" x="x" data={s.trend.map((b) => ({ ...b, x: bucketLabel(b.bucket, s.range.bucket) }))} series={[{ key: "success", name: "Successful", color: "var(--accent)" }, { key: "failure", name: "Failed", color: "var(--critical)" }]} /></Card>
              <Card title="Logins by hour" description={`${s.range.timezone.replace("_", " ")} time`} className="lg:col-span-5"><Columns label="Login attempts by hour of day" x="x" data={s.hourly_logins.map((h) => ({ x: String(h.hour).padStart(2, "0"), count: h.count }))} series={[{ key: "count", name: "Login attempts", color: "var(--accent)" }]} /></Card>
            </div>
          );
        }}
      </Query>
      <Card title="Suspicious sessions" description="Grouped by customer, device and network" className="mt-4" flush>
        {sessions.data ? sessions.data.length ? (
          <div className="overflow-x-auto border-t border-line" role="region" aria-label="Suspicious sessions" tabIndex={0}>
            <table className="w-full text-left text-meta">
              <thead><tr className="bg-elevated/50 text-muted">{["Customer", "Network and device", "Failed", "Signed in", "Highest score", "Last seen"].map((h) => <th key={h} scope="col" className="px-3 py-2.5 font-medium whitespace-nowrap first:pl-5 last:pr-5">{h}</th>)}</tr></thead>
              <tbody>{sessions.data.map((s) => (
                <tr key={`${s.account_id}${s.device_id}${s.ip_address}`} className="border-t border-line">
                  <td className="px-3 py-2.5 pl-5"><TextLink to={`/transactions?account=${s.account_id}`}>{s.holder_name}</TextLink></td>
                  <td className="px-3 py-2.5"><Mono className="block">{s.ip_address ?? "–"}</Mono><Mono className="text-muted">{s.device_id ?? "–"}</Mono></td>
                  <td className="num px-3 py-2.5">{s.failures} of {s.events}</td>
                  <td className="px-3 py-2.5">{s.signed_in ? <Badge tone="warning">Yes</Badge> : <Badge>No</Badge>}</td>
                  <td className="px-3 py-2.5"><Score value={s.max_score} level={sessionScore(s.max_score)} /></td>
                  <td className="px-3 py-2.5 pr-5"><Time iso={s.last_seen} /></td>
                </tr>))}</tbody>
            </table>
          </div>
        ) : <EmptyState title="No suspicious sessions in this period" /> : sessions.error ? <ErrorState error={sessions.error} onRetry={() => void sessions.refetch()} /> : <CardSkeleton className="border-0" />}
      </Card>
      <Card title="All authentication events" className="mt-4" flush>
        <FilterBar>
          <SearchBox url={url} placeholder="Search customer, IP or device" />
          <FilterSelect url={url} name="type" label="Any event" options={["login", "otp_verification", "password_reset", "device_change"].map((v) => ({ value: v, label: label(v) }))} />
          <FilterSelect url={url} name="outcome" label="Any outcome" options={[{ value: "success", label: "Success" }, { value: "failure", label: "Failure" }]} />
          <ClearFilters url={url} names={FILTERS} />
        </FilterBar>
        <DataTable q={q} columns={columns} label="Authentication events" url={url} defaultSort="-occurred_at" empty={<NoResults url={url} names={FILTERS} title="No authentication events in this period" action={<RunSimulator />}>Try a longer period, or run a simulation.</NoResults>} />
      </Card>
    </>
  );
}
