import { RotateCcw } from "lucide-react";
import { useState } from "react";
import { useAuth } from "@/app/auth";
import { api } from "@/lib/api";
import { count, dateTime, money } from "@/lib/format";
import { useAction, useGet, useList } from "@/lib/hooks";
import type { ModelVersion, Prediction, Rule, Weight } from "@/lib/types";
import { Tabs } from "@/ui/overlays";
import { Badge, Button, Card, CardSkeleton, cx, EmptyState, Field, Input, Mono, PageHeader, Query, Score, Select, Switch, TextLink } from "@/ui/primitives";
import { type Column, DataTable, FilterBar, useUrlState } from "@/ui/table";
import { TryButton } from "./backtest";
import { ConfusionLine, Metrics, Time } from "./shared";

function RuleCard({ r, editable }: { r: Rule; editable: boolean }) {
  const initial = () => Object.fromEntries(r.thresholds.map((t) => [t.key, String(t.value)]));
  const [values, setValues] = useState<Record<string, string>>(initial);
  const save = useAction((body: object) => api.patch<Rule>(`/detection-rules/${r.code}`, body), { success: `${r.code} updated` });
  const dirty = r.thresholds.some((t) => Number(values[t.key]) !== t.value || values[t.key] === "");
  const valid = r.thresholds.every((t) => values[t.key] !== "" && Number(values[t.key]) >= t.minimum && Number(values[t.key]) <= t.maximum);
  const numbers = () => Object.fromEntries(Object.entries(values).map(([k, v]) => [k, Number(v)]));
  const custom = r.thresholds.some((t) => t.value !== t.default);
  return (
    <li className={cx("grid gap-4 px-5 py-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]", !r.enabled && "bg-bg/40")}>
      <div className="flex gap-4">
        <Switch label={`${r.name} enabled`} checked={r.enabled} disabled={!editable || save.isPending} onChange={(enabled) => save.mutate({ enabled })} />
        <div className="min-w-0"><p className="font-medium"><Mono className="mr-2 text-muted">{r.code}</Mono>{r.name}</p><p className="mt-1 text-meta text-muted">{r.description}</p>
          <p className="mt-2 flex flex-wrap gap-1.5"><Badge>{r.factor_label}</Badge>{!r.enabled && <Badge tone="warning">Off</Badge>}{custom && <Badge tone="indigo">Customised</Badge>}</p></div>
      </div>
      <form onSubmit={(e) => { e.preventDefault(); save.mutate({ thresholds: numbers() }); }}>
        <div className="grid gap-3 sm:grid-cols-3">{r.thresholds.map((t) => <Field key={t.key} label={`${t.label}${t.unit && t.unit !== "hour" ? ` (${t.unit === "currency" ? "₹" : t.unit})` : ""}`}>{(p) => <Input {...p} type="number" step="any" min={t.minimum} max={t.maximum} required disabled={!editable} value={values[t.key]} onChange={(e) => setValues({ ...values, [t.key]: e.target.value })} className="num" />}</Field>)}</div>
        <div className="mt-3 flex min-h-8 flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 text-meta text-muted"><input type="checkbox" className="size-4 accent-[var(--accent)]" disabled={!editable || save.isPending} checked={r.alert_always} onChange={(e) => save.mutate({ alert_always: e.target.checked })} />Always raise an alert, whatever the score</label>
          {editable && <span className="flex flex-wrap gap-2">{custom && !dirty && <Button size="sm" variant="ghost" onClick={() => { const d = Object.fromEntries(r.thresholds.map((t) => [t.key, t.default])); setValues(Object.fromEntries(Object.entries(d).map(([k, v]) => [k, String(v)]))); save.mutate({ thresholds: d }); }}><RotateCcw className="size-3.5" aria-hidden />Restore defaults</Button>}{dirty && <><Button size="sm" variant="ghost" onClick={() => setValues(initial())}>Discard</Button><TryButton title={`Try a change to ${r.name}`} disabled={!valid} saving={save.isPending} proposal={() => ({ rules: { [r.code]: { thresholds: numbers() } } })} onSave={() => save.mutate({ thresholds: numbers() })} /><Button size="sm" type="submit" variant="primary" disabled={!valid} loading={save.isPending}>Save</Button></>}</span>}
        </div>
      </form>
    </li>
  );
}

function Weights({ editable }: { editable: boolean }) {
  const q = useGet<Weight[]>("/detection-rules/weights");
  return <Query q={q}>{(w) => <WeightsForm key={w.map((x) => x.weight).join()} w={w} editable={editable} />}</Query>;
}
function WeightsForm({ w, editable }: { w: Weight[]; editable: boolean }) {
  const [v, setV] = useState<Record<string, number>>(() => Object.fromEntries(w.map((x) => [x.factor, x.weight])));
  const save = useAction(() => api.put("/detection-rules/weights", { weights: v }), { success: "Weights saved. New events use them from now on." });
  const total = Object.values(v).reduce((a, b) => a + b, 0);
  const dirty = w.some((x) => v[x.factor] !== x.weight);
  return (
    <Card title="Scoring weights" description="The most each factor can add to a score. Weights total 100. Past scores keep the weights they were calculated with.">
      <ul className="space-y-4">{w.map((x) => (
        <li key={x.factor} className="grid items-center gap-x-5 gap-y-1 sm:grid-cols-[12rem_1fr_5rem]"><label htmlFor={`w-${x.factor}`}>{x.label}</label><input id={`w-${x.factor}`} type="range" min={0} max={60} disabled={!editable} value={v[x.factor]} onChange={(e) => setV({ ...v, [x.factor]: Number(e.target.value) })} className="w-full accent-[var(--accent)]" /><span className="num text-right font-medium">{v[x.factor]}{v[x.factor] !== x.default && <span className="ml-1.5 text-caption font-normal text-muted">was {x.default}</span>}</span></li>))}</ul>
      <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
        <p role="status" className={cx("num", total !== 100 && "text-critical-text")}>Total <span className="font-semibold">{total}</span> of 100{total !== 100 && `. ${total > 100 ? `Remove ${total - 100}` : `Add ${100 - total}`} to save.`}</p>
        {editable && <span className="flex flex-wrap items-center gap-2"><Button variant="ghost" onClick={() => setV(Object.fromEntries(w.map((x) => [x.factor, x.default])))}>Use defaults</Button>{dirty && <TryButton title="Try these scoring weights" disabled={total !== 100} saving={save.isPending} proposal={() => ({ weights: v })} onSave={() => save.mutate(undefined)} />}<Button variant="primary" disabled={!dirty || total !== 100} loading={save.isPending} onClick={() => save.mutate(undefined)}>Save weights</Button></span>}
      </div>
    </Card>
  );
}

const ALGO = { isolation_forest: "Isolation Forest", logistic_regression: "Logistic Regression" };
function Models() {
  const { can } = useAuth();
  const manage = can("ml:manage");
  const [algorithm, setAlgorithm] = useState("isolation_forest");
  const [share, setShare] = useState("5");
  const [picked, setPicked] = useState<string | null>(null);
  const q = useGet<ModelVersion[]>("/fraud/models");
  const train = useAction(() => api.post<ModelVersion>("/fraud/models/train", { algorithm, contamination: Number(share) / 100 }), { success: (m) => `${ALGO[m.algorithm]} version ${m.version} trained`, onSuccess: (m) => setPicked(m.id) });
  const toggle = useAction((m: ModelVersion) => api.post(`/fraud/models/${m.id}/${m.is_active ? "deactivate" : "activate"}`), { success: "Model updated" });
  return (
    <div className="grid gap-4">
      {manage && <Card title="Train a model" description="Models add a separate anomaly score next to the rule score. They never change it.">
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); train.mutate(undefined); }}>
          <Field label="Algorithm" className="w-full sm:w-72">{(p) => <Select {...p} value={algorithm} onChange={(e) => setAlgorithm(e.target.value)} options={[{ value: "isolation_forest", label: "Isolation Forest (no labels needed)" }, { value: "logistic_regression", label: "Logistic Regression (needs labels)" }]} />}</Field>
          {algorithm === "isolation_forest" && <Field label="Share to flag as unusual (%)" className="w-full sm:w-56">{(p) => <Input {...p} type="number" min={0.5} max={30} step={0.5} required value={share} onChange={(e) => setShare(e.target.value)} />}</Field>}
          <Button type="submit" variant="primary" loading={train.isPending}>{train.isPending ? "Training" : "Train model"}</Button>
        </form>
        <p className="mt-3 text-meta text-muted">{algorithm === "isolation_forest" ? "Learns from the oldest 70% of scored transactions and is measured on the newest 30%." : "Available once the training period holds at least 30 fraud and 100 normal labels, from simulations or resolved alerts."}</p>
      </Card>}
      <Query q={q}>{(models) => {
        if (!models.length) return <Card><EmptyState title="No model trained yet">Rules score every event on their own. A model needs at least 200 scored transactions.</EmptyState></Card>;
        const m = models.find((x) => x.id === picked) ?? models.find((x) => x.is_active) ?? models[0]!;
        return (
          <div className="grid items-start gap-4 lg:grid-cols-12">
            <Card title="Versions" className="lg:col-span-4" flush><ul className="divide-y divide-line overflow-hidden rounded-b-card border-t border-line">{models.map((x) => <li key={x.id} className={cx("flex items-center gap-3 pr-4", x.id === m.id && "bg-elevated/70")}><button type="button" aria-pressed={x.id === m.id} onClick={() => setPicked(x.id)} className="min-w-0 flex-1 px-5 py-3 text-left -outline-offset-2"><span className="block font-medium">{ALGO[x.algorithm]} v{x.version}</span><span className="block text-meta text-muted">{dateTime(x.created_at)}, {count(x.training_rows)} rows</span></button>{x.is_active && <Badge tone="success">Active</Badge>}</li>)}</ul></Card>
            <Card title={`${ALGO[m.algorithm]} v${m.version}`} description={`Measured on ${count(m.metrics.holdout_rows)} transactions it had not seen: ${m.metrics.holdout_fraud} fraud, ${m.metrics.holdout_normal} normal`} className="lg:col-span-8" actions={manage && <Button size="sm" variant={m.is_active ? "secondary" : "primary"} loading={toggle.isPending} onClick={() => toggle.mutate(m)}>{m.is_active ? "Deactivate" : "Activate"}</Button>}>
              {m.metrics.available ? <div className="space-y-4"><Metrics m={m.metrics} /><ConfusionLine m={m.metrics} />
                <div><h3 className="font-medium">False positives</h3>{m.metrics.false_positives?.length ? <ul className="mt-2 divide-y divide-line">{m.metrics.false_positives.map((f) => <li key={f.transaction_id} className="flex justify-between gap-4 py-2 text-meta"><TextLink to={`/transactions/${f.transaction_id}`}>Review transaction</TextLink><span className="num text-muted">Model score {f.score.toFixed(2)}</span></li>)}</ul> : <p className="mt-1 text-meta text-muted">None in the test period.</p>}</div></div> : <p>{m.metrics.reason}</p>}
              <p className="mt-4 border-t border-line pt-4 text-meta text-muted">{m.metrics.note}</p>
            </Card>
            <div className="lg:col-span-12"><Predictions m={m} /></div>
          </div>
        );
      }}</Query>
    </div>
  );
}
const predictionColumns: Column<Prediction>[] = [
  { key: "w", header: "Transaction", cell: (p) => <TextLink to={`/transactions/${p.transaction_id}`}>{p.holder_name}</TextLink> },
  { key: "a", header: "Amount", align: "right", cell: (p) => money(p.amount, p.currency) },
  { key: "m", header: "Model score", align: "right", cell: (p) => p.score.toFixed(2) },
  { key: "x", header: "Model view", cell: (p) => (p.is_anomaly ? <Badge tone="warning">Unusual</Badge> : <Badge>Typical</Badge>) },
  { key: "r", header: "Rule score", from: "sm", cell: (p) => <Score value={p.rule_score} level={p.rule_level} /> },
  { key: "t", header: "Scored", from: "sm", cell: (p) => <Time iso={p.created_at} /> },
];
function Predictions({ m }: { m: ModelVersion }) {
  const url = useUrlState();
  const only = url.get("unusual") === "true";
  const q = useList<Prediction>(`/fraud/models/${m.id}/predictions`, { anomalies_only: only, page: url.page, page_size: 10 });
  return <Card title="Prediction history" description={`Transactions scored by version ${m.version} while it was active`} flush><FilterBar><label className="flex items-center gap-2"><input type="checkbox" className="size-4 accent-[var(--accent)]" checked={only} onChange={(e) => url.set({ unusual: e.target.checked ? "true" : undefined })} />Unusual only</label></FilterBar><DataTable q={q} columns={predictionColumns} label="Predictions" url={url} empty={<EmptyState title="No predictions yet">{m.is_active ? "New transactions will appear here as they are scored." : "Activate this version to start scoring new transactions."}</EmptyState>} /></Card>;
}

export default function Detection() {
  const { can } = useAuth();
  const editable = can("rules:manage");
  const url = useUrlState();
  const rules = useGet<Rule[]>("/detection-rules");
  return (
    <>
      <PageHeader title="Fraud Detection" description={editable ? "Tune what counts as suspicious. Every change is versioned and written to the audit log." : "How events are scored. Your role can view these settings but not change them."} />
      <Tabs label="Detection settings" value={url.get("tab") || "rules"} onChange={(v) => url.set({ tab: v === "rules" ? undefined : v, unusual: undefined })} tabs={[
        { value: "rules", label: "Rules", content: <Query q={rules} skeleton={<CardSkeleton lines={12} />}>{(rs) => <Card title="Detection rules" description={`${rs.filter((r) => r.enabled).length} of ${rs.length} on. Rules that share a factor count once per event.`} flush><ul className="divide-y divide-line border-t border-line">{rs.map((r) => <RuleCard key={`${r.code}-${r.version}`} r={r} editable={editable} />)}</ul></Card>}</Query> },
        { value: "weights", label: "Scoring weights", content: <Weights editable={editable} /> },
        { value: "models", label: "Anomaly models", content: <Models /> },
      ]} />
    </>
  );
}
