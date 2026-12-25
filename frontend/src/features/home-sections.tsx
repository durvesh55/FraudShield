import { BellRing, Check, ChevronDown, FileCheck2, FileText, Gauge, Inbox, Link2, Link2Off, ListChecks, Minus, SearchCheck, ShieldAlert } from "lucide-react";
import { type CSSProperties, type ReactNode, useEffect, useState } from "react";
import { TAKEOVER, total } from "@/features/takeover";
import { Button, cx, SeverityBadge } from "@/ui/primitives";

export const wrap = "mx-auto w-full max-w-[78rem] px-5 sm:px-8";
export const h2 = "max-w-[24ch] font-display text-[clamp(1.875rem,3.4vw,2.75rem)] leading-[1.1] font-bold tracking-[-0.025em]";
export const lead = "mt-4 max-w-[60ch] text-[1.0625rem] leading-relaxed text-muted";

/** Transaction streams crossing the band; a few pulses travel along them. */
export function Streams({ className }: { className?: string }) {
  const lines = Array.from({ length: 13 }, (_, i) => `M-40 ${40 + i * 46} C 300 ${10 + i * 40}, 520 ${330 + (i - 6) * 9}, 760 ${300 + (i - 6) * 12} S 1220 ${60 + i * 44}, 1500 ${20 + i * 50}`);
  return (
    <svg aria-hidden viewBox="0 0 1440 620" preserveAspectRatio="none" className={cx("absolute inset-0 size-full", className)} fill="none">
      {lines.map((d, i) => <path key={i} d={d} stroke="#fff" strokeOpacity={0.2} vectorEffect="non-scaling-stroke" />)}
      {[1, 4, 7, 10].map((i, n) => <path key={i} d={lines[i]} pathLength={100} className="pulse-line" stroke="#ffe14d" strokeWidth={2} strokeLinecap="round" vectorEffect="non-scaling-stroke" style={{ animationDelay: `${n * -2.3}s` }} />)}
    </svg>
  );
}

const last = TAKEOVER[TAKEOVER.length - 1]!;
/** The product, with two details lifted off its surface. The cards repeat what the picture and the story below already say. */
export function HeroStage() {
  return (
    <div className="stand relative [transform-style:preserve-3d]">
      <div className="overflow-hidden rounded-xl border border-white/20 shadow-[0_40px_90px_-30px_rgb(4_15_40/0.75)]">
        <img src="/home-queue.webp" width={2160} height={1290} fetchPriority="high" alt="The FraudShield alert queue, listing each alert with its severity, score, customer and the rules that fired" className="w-full max-sm:w-[190%] max-sm:max-w-none max-sm:-translate-x-[9%]" />
      </div>
      <div aria-hidden className="float-card absolute -right-4 bottom-16 hidden w-80 rounded-xl border border-line bg-surface p-5 md:block xl:-right-12" style={{ "--z": "70px" } as CSSProperties}>
        <div className="flex items-center justify-between"><span className="font-display text-[2.75rem] leading-none font-bold tracking-tight">{total(last)}</span><SeverityBadge level="CRITICAL" /></div>
        <ul className="mt-4 space-y-2.5">
          {last.parts.map(([name, points]) => (
            <li key={name}><span className="flex justify-between text-meta"><span>{name}</span><span className="num font-semibold">+{points}</span></span>
              <span className="mt-1 block h-1.5 rounded-full bg-elevated"><span className="block h-full rounded-full bg-critical" style={{ width: `${points * 5}%` }} /></span></li>
          ))}
        </ul>
      </div>
      <div aria-hidden className="float-card absolute -left-4 bottom-28 hidden w-72 items-start gap-3 rounded-xl border border-line bg-surface p-4 lg:flex xl:-left-12" style={{ "--z": "110px" } as CSSProperties}>
        <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-critical/12 text-critical-text"><BellRing className="size-5" /></span>
        <span><span className="block font-semibold">Large transfer to new beneficiary</span><span className="mt-0.5 block text-meta text-muted">₹6,94,517, three minutes after the payee was added</span></span>
      </div>
    </div>
  );
}

const FACTS = [["10", "detection rules, each with thresholds you set"], ["7", "weighted factors behind every score"], ["8", "simulated scenarios to test against"], ["5", "roles, from viewer to administrator"]] as const;
export function Facts() {
  return (
    <dl className="grid gap-x-10 gap-y-8 text-white sm:grid-cols-2 lg:grid-cols-4">
      {FACTS.map(([n, text]) => <div key={text} className="flex flex-col border-l-2 border-lemon pl-5"><dt className="order-2 mt-1.5 max-w-[24ch] text-white">{text}</dt><dd className="num font-display text-[2.75rem] leading-none font-bold tracking-tight">{n}</dd></div>)}
    </dl>
  );
}

const TINTS = ["bg-tint-sky", "bg-tint-lilac", "bg-tint-lemon", "bg-tint-coral", "bg-tint-mint"];
const STAGES = [
  { icon: Inbox, title: "Events arrive", text: "Payments, sign-ins, code checks and new payees come in over one API." },
  { icon: ListChecks, title: "Rules check them", text: "Each event is compared with that customer's own history." },
  { icon: Gauge, title: "A score is built", text: "Every rule that fires adds points, and says why it did." },
  { icon: ShieldAlert, title: "An alert opens", text: "Related events on one account join a single alert." },
  { icon: SearchCheck, title: "Your team decides", text: "Analysts investigate, keep evidence and record the outcome." },
];
export function Pipeline() {
  return (
    <ol className="relative mt-12 grid gap-y-8 lg:grid-cols-5 lg:gap-x-6">
      <li aria-hidden className="absolute top-7 bottom-7 left-7 w-px bg-line lg:top-7 lg:right-[10%] lg:bottom-auto lg:left-7 lg:h-px lg:w-auto"><span className="runner absolute size-2 rounded-full bg-accent" /></li>
      {STAGES.map(({ icon: Icon, title, text }, i) => (
        <li key={title} className="relative flex gap-5 lg:block">
          <span className={cx("flex size-14 shrink-0 items-center justify-center rounded-xl text-ink", TINTS[i])}><Icon className="size-6" aria-hidden /></span>
          <div className="lg:mt-5"><h3 className="font-display text-[1.1875rem] font-bold">{title}</h3><p className="mt-1.5 max-w-[34ch] text-muted">{text}</p></div>
        </li>
      ))}
    </ol>
  );
}

function Tile({ title, text, className, children }: { title: string; text: string; className?: string; children?: ReactNode }) {
  return (
    <article className={cx("flex flex-col overflow-hidden rounded-2xl p-6 sm:p-7", className)}>
      <h3 className="font-display text-[1.3125rem] leading-snug font-bold tracking-tight">{title}</h3>
      <p className="mt-2 max-w-[56ch] text-muted">{text}</p>
      {children && <div className="mt-6 flex flex-1 flex-col justify-end">{children}</div>}
    </article>
  );
}

const ENTRIES = ["Alert opened", "Evidence uploaded", "Incident resolved"];
const digest = async (s: string) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)))].map((b) => b.toString(16).padStart(2, "0")).join("");
/** Works like the real audit log: each fingerprint covers the entry and the fingerprint before it. Hashes are computed in the browser. */
function ChainDemo() {
  const [altered, setAltered] = useState(false);
  const [hashes, setHashes] = useState<{ stored: string[]; now: string[] } | null>(null);
  useEffect(() => {
    let live = true;
    const chain = async (rows: string[]) => { const out: string[] = []; for (const r of rows) out.push(await digest((out.at(-1) ?? "") + r)); return out; };
    if (globalThis.crypto?.subtle) void Promise.all([chain(ENTRIES), chain(altered ? ["Alert opened", "Evidence deleted", "Incident resolved"] : ENTRIES)]).then(([stored, now]) => { if (live) setHashes({ stored: stored!, now: now! }); });
    return () => { live = false; };
  }, [altered]);
  return (
    <>
      <ol className="space-y-2">
        {ENTRIES.map((e, i) => {
          const bad = altered && i > 0, Icon = bad ? Link2Off : Link2;
          return (
            <li key={e} className={cx("flex items-center gap-3 rounded-lg border px-3.5 py-2.5 transition-colors", bad ? "border-critical/60 bg-surface" : "border-transparent bg-surface")}>
              <Icon className={cx("size-4 shrink-0", bad ? "text-critical-text" : "text-success-text")} aria-hidden />
              <span className="flex-1">{altered && i === 1 ? "Evidence deleted" : e}</span>
              <span className={cx("font-mono text-caption", bad ? "text-critical-text" : "text-muted")}>{hashes?.now[i]?.slice(0, 10)}</span>
            </li>
          );
        })}
      </ol>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button size="sm" onClick={() => setAltered(!altered)}>{altered ? "Restore the entry" : "Alter the second entry"}</Button>
        <p role="status" className={cx("text-meta", altered ? "text-critical-text" : "text-muted")}>{altered ? "The chain breaks from that entry on." : "All three entries check out."}</p>
      </div>
    </>
  );
}

const GROUPED = [["02:11", "Failed login", 36], ["02:14", "Failed code check", 37], ["02:20", "₹6,94,517 transfer", 85]] as const;
const SCENARIOS = ["Account takeover", "Transaction burst", "New beneficiary, high-value transfer", "Repeated failed authentication", "Unusual IP and device", "Authentication anomaly, then transfer", "Unusual behavioural activity", "Normal banking activity"];

export function Features() {
  return (
    <div className="mt-12 grid gap-5 lg:grid-cols-6">
      <Tile className="bg-tint-sky lg:col-span-4 lg:row-span-2 lg:[contain:size]" title="Every score explains itself" text="Each alert lists the rules that fired, the values that set them off and the points they added. Two rules that notice the same thing count once.">
        <img src="/home-alert.webp" width={1680} height={1254} loading="lazy" alt="A critical FraudShield alert scoring 85 out of 100, with each contributing factor and rule listed" className="settle -mr-7 -mb-7 w-[calc(100%+1.75rem)] max-w-none flex-1 rounded-tl-xl object-cover object-left-top lg:min-h-0 border-t border-l border-line shadow-lg" />
      </Tile>
      <Tile className="bg-tint-coral lg:col-span-2" title="One case, not many alarms" text="Events on the same account are folded into one alert, so analysts see the story.">
        <ul className="space-y-2">{GROUPED.map(([t, e, s]) => <li key={t} className="flex items-center gap-3 rounded-lg bg-surface px-3.5 py-2"><span className="num text-meta text-muted">{t}</span><span className="flex-1">{e}</span><span className="num font-semibold">{s}</span></li>)}</ul>
        <div aria-hidden className="mx-auto h-5 w-px bg-control" />
        <p className="flex items-center justify-between gap-3 rounded-lg border border-critical/50 bg-surface px-3.5 py-2.5 font-semibold">One critical alert<SeverityBadge level="CRITICAL" /></p>
      </Tile>
      <Tile className="bg-tint-lemon lg:col-span-2" title="Rehearse the attack" text="Play any of these through the live detection pipeline. Everything it creates is marked as simulated.">
        <ul className="flex flex-wrap gap-2">{SCENARIOS.map((s) => <li key={s} className="rounded-md bg-surface px-2.5 py-1 text-meta">{s}</li>)}</ul>
      </Tile>
      <Tile className="bg-tint-lilac lg:col-span-3" title="An audit log that shows tampering" text="Each entry is sealed with the one before it. Try changing history."><ChainDemo /></Tile>
      <Tile className="bg-tint-mint lg:col-span-3" title="Evidence and reports that hold up" text="Files are fingerprinted on upload and checked again before every download. A finished case exports with its scores, notes and timeline.">
        <ul className="space-y-2">
          {([[FileCheck2, "bank-statement.pdf", "SHA-256 matches"], [FileCheck2, "login-history.csv", "SHA-256 matches"], [FileText, "Investigation report", "PDF or CSV"]] as const).map(([Icon, name, note]) => (
            <li key={name} className="flex items-center gap-3 rounded-lg bg-surface px-3.5 py-3"><Icon className="size-5 shrink-0 text-accent-text" aria-hidden /><span className="flex-1 font-medium">{name}</span><span className="text-meta text-muted">{note}</span></li>
          ))}
        </ul>
      </Tile>
    </div>
  );
}

const ROLES = ["Administrator", "Manager", "Analyst", "Auditor", "Viewer"];
/** Mirrors ROLE_PERMISSIONS in backend/app/core/permissions.py. */
const ACCESS: [string, number[]][] = [
  ["See dashboards, transactions and alerts", [1, 1, 1, 1, 1]],
  ["Work on alerts and investigations", [1, 1, 1, 0, 0]],
  ["Open evidence and export reports", [1, 1, 1, 1, 0]],
  ["Read the audit log", [1, 1, 0, 1, 0]],
  ["Change detection rules", [1, 1, 0, 0, 0]],
  ["Manage users and the organization", [1, 0, 0, 0, 0]],
];
export function AccessTable() {
  return (
    <div role="region" aria-label="Access by role" tabIndex={0} className="overflow-x-auto rounded-xl border border-white/15 bg-white/5">
      <table className="w-full min-w-[44rem] text-left">
        <thead><tr className="border-b border-white/15"><th scope="col" className="px-5 py-4 font-semibold">What people can do</th>{ROLES.map((r) => <th key={r} scope="col" className="px-3 py-4 text-center font-semibold">{r}</th>)}</tr></thead>
        <tbody>{ACCESS.map(([what, who]) => (
          <tr key={what} className="border-b border-white/10 last:border-b-0"><th scope="row" className="px-5 py-3.5 font-normal">{what}</th>
            {who.map((yes, i) => <td key={i} className="px-3 py-3.5 text-center">{yes ? <Check className="inline size-4.5 text-lemon" aria-hidden /> : <Minus className="inline size-4 text-[#a9bbff]" aria-hidden />}<span className="sr-only">{yes ? "Yes" : "No"}</span></td>)}</tr>
        ))}</tbody>
      </table>
    </div>
  );
}

const FAQ = [
  ["Does FraudShield block payments or freeze accounts?", "No. It watches, scores and explains. People decide what happens next, in your own banking systems."],
  ["What does a score out of 100 mean?", "It says how urgently an event deserves a look. It is the sum of the points shown beside it, not the probability that something is fraud."],
  ["How does our data get in?", "Your systems send events to a REST API, one at a time or up to 200 together. Sending the same event twice is safe: it is stored once."],
  ["Does it use machine learning?", "Optionally. You can train an anomaly model on your own organization's history. Its result appears beside the rule score and never changes it."],
  ["Are one-time codes or passwords of our customers stored?", "No. FraudShield records only whether a check passed or failed. The API rejects any field it does not know, so a code cannot slip in."],
] as const;
export function Faq() {
  return (
    <div className="divide-y divide-line border-y border-line">
      {FAQ.map(([q, a]) => (
        <details key={q} name="faq" className="group">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-6 py-5 text-[1.0625rem] font-semibold [&::-webkit-details-marker]:hidden">{q}<ChevronDown className="size-5 shrink-0 text-muted transition-transform duration-200 group-open:rotate-180" aria-hidden /></summary>
          <p className="max-w-[68ch] pb-6 leading-relaxed text-muted">{a}</p>
        </details>
      ))}
    </div>
  );
}
