import { ArrowRight, FileCheck2, FileText, Fingerprint, KeyRound, Lock, Moon, ScrollText, SearchCheck, Siren, Sun, Users } from "lucide-react";
import { type CSSProperties, useEffect, useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/app/auth";
import { useTheme } from "@/app/theme";
import { Logo } from "@/layout/AppShell";
import type { Level } from "@/lib/types";
import { RiskOrbit } from "@/scene/RiskOrbit";
import { Button, cx, IconButton, LEVEL_VAR, SeverityBadge } from "@/ui/primitives";

/** Example mix for the picture. The page is public, so no organization's numbers are available here. */
const EXAMPLE = { LOW: 170, MEDIUM: 10, HIGH: 4, CRITICAL: 2 };

/** One account takeover from the seeded demo data, with the scores the detection engine gave it. */
type Part = [name: string, points: number];
const DEVICE: Part = ["Unusual IP/device", 15], TIMING: Part = ["Unusual timing", 10];
const CASE: { time: string; title: string; text: string; level: Level | null; parts: Part[] }[] = [
  { time: "02:10", title: "Three failed logins", text: "Someone tries a password from a device and network this customer has never used, in the middle of the night.", level: "LOW", parts: [DEVICE, TIMING] },
  { time: "02:11", title: "A fourth failure", text: "Repeated failures become a signal of their own. FraudShield raises an alert here, eight minutes before any money moves.", level: "MEDIUM", parts: [DEVICE, ["Authentication anomaly", 11], TIMING] },
  { time: "02:14", title: "Password reset, then a sign-in", text: "The attacker is in. Alone, each step looks ordinary, so the score drops back. The history is kept.", level: "LOW", parts: [DEVICE, TIMING] },
  { time: "02:17", title: "A new payee is added", text: "Adding a payee is not scored by itself. It is remembered and counted against whatever comes next.", level: null, parts: [] },
  { time: "02:20", title: "₹6,94,517 leaves the account", text: "Now everything lines up. The transfer joins the same alert, which becomes critical with every reason attached.", level: "CRITICAL", parts: [["Unusual amount", 20], DEVICE, ["New beneficiary", 15], ["Authentication anomaly", 15], TIMING, ["Behavioural deviation", 10]] },
];

const SIDE = 150, RISE = 2.35;
/** The score as a stack of blocks, each as tall as the points it adds. Drawn with CSS 3D; the same figures are listed next to it. */
function ScoreStack({ parts, level }: { parts: Part[]; level: Level | null }) {
  const color = level ? LEVEL_VAR[level] : "var(--muted)";
  let base = 0;
  const slabs = Array.from({ length: 6 }, (_, i) => {
    const points = parts[i]?.[1] ?? 0, z = base;
    base += points * RISE;
    return { i, z: points ? z : base + 90, h: points ? points * RISE - 3 : 24, on: points > 0 };
  });
  const face = "absolute transition-all duration-500 ease-out";
  return (
    <div aria-hidden className="flex h-90 items-end justify-center pb-16" style={{ perspective: "1100px" }}>
      <div className="relative" style={{ width: SIDE, height: SIDE, transformStyle: "preserve-3d", transform: "rotateX(60deg) rotateZ(45deg)" }}>
        <div className="absolute -inset-5 rounded-card border border-accent/40 bg-accent/10" />
        {slabs.map(({ i, z, h, on }) => {
          const tone = (dark: number): CSSProperties => ({ opacity: on ? 1 : 0, background: `color-mix(in oklab, color-mix(in oklab, ${color} ${100 - (i % 3) * 16}%, white), black ${dark}%)` });
          const top = z + h;
          return (
            <div key={i} className="absolute inset-0" style={{ transformStyle: "preserve-3d" }}>
              <div className={cx(face, "inset-0")} style={{ ...tone(0), transform: `translateZ(${top}px)`, transitionDelay: `${i * 50}ms` }} />
              <div className={cx(face, "left-0 w-full origin-top")} style={{ ...tone(16), top: SIDE, height: h, transform: `translateZ(${top}px) rotateX(-90deg)`, transitionDelay: `${i * 50}ms` }} />
              <div className={cx(face, "top-0 h-full origin-left")} style={{ ...tone(32), left: SIDE, width: h, transform: `translateZ(${top}px) rotateY(90deg)`, transitionDelay: `${i * 50}ms` }} />
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Takeover() {
  const [at, setAt] = useState(CASE.length - 1);
  const step = CASE[at]!;
  const score = step.parts.reduce((n, [, p]) => n + p, 0);
  return (
    <div className="panel grid overflow-hidden lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
      <ol className="border-b border-line p-3 sm:p-5 lg:border-r lg:border-b-0">
        {CASE.map((s, i) => (
          <li key={s.time}>
            <button type="button" aria-pressed={i === at} onClick={() => setAt(i)} className={cx("flex w-full gap-4 rounded-control border px-4 py-3 text-left transition-colors", i === at ? "border-accent/30 bg-accent/10" : "border-transparent hover:bg-elevated")}>
              <span className={cx("num pt-px font-medium", i === at ? "text-accent-text" : "text-muted")}>{s.time}</span>
              <span className="min-w-0"><span className="block font-semibold">{s.title}</span>{i === at && <span className="mt-1 block text-muted">{s.text}</span>}</span>
            </button>
          </li>
        ))}
      </ol>
      <div className="grid items-center gap-x-4 p-5 sm:grid-cols-[1.2fr_1fr] sm:p-8" style={{ background: "var(--hero)" }}>
        <ScoreStack parts={step.parts} level={step.level} />
        <div aria-live="polite" className="sm:min-h-72">
          {step.level ? <><p className="flex flex-wrap items-center gap-3"><span className="font-display text-[3.5rem] leading-none font-extrabold tracking-tight">{score}</span><SeverityBadge level={step.level} /></p>
            <ul className="mt-5 divide-y divide-line">{[...step.parts].reverse().map(([name, points]) => <li key={name} className="flex justify-between gap-3 py-2"><span>{name}</span><span className="num font-semibold">+{points}</span></li>)}</ul></>
            : <><p className="font-display text-title font-extrabold tracking-tight">Not scored</p><p className="mt-2 text-muted">Kept as context for later events on this account.</p></>}
        </div>
      </div>
    </div>
  );
}

const WORK = [
  { icon: Siren, title: "Triage", text: "Related events on one account share a single alert, so the queue holds cases instead of noise." },
  { icon: SearchCheck, title: "Investigate", text: "Open an investigation from the alert, assign it, and keep notes and decisions on one timeline." },
  { icon: FileCheck2, title: "Preserve evidence", text: "Each file is fingerprinted with SHA-256 on upload and can be checked again at any time." },
  { icon: FileText, title: "Report", text: "Export the finished investigation as a PDF or CSV, with the scores and the reasons behind them." },
];
const TRUST = [
  { icon: Lock, title: "Separated in the database", text: "PostgreSQL row-level security keeps each organization's records apart, even if application code makes a mistake." },
  { icon: ScrollText, title: "Tamper-evident audit log", text: "Every entry is chained to the one before it. One click checks that nothing has been altered." },
  { icon: KeyRound, title: "No one-time codes, ever", text: "FraudShield records whether a code check passed. There is no field that could hold the code itself." },
  { icon: Users, title: "Access by role", text: "Admins, managers, analysts, auditors and viewers each see and change only what their role allows." },
];

function Entry({ large }: { large?: boolean }) {
  const { state } = useAuth();
  const inside = state.status === "in";
  return <Button asChild variant="primary" className={large ? "h-12 px-6 text-section" : undefined}><Link to={inside ? "/dashboard" : "/login"}>{inside ? "Open Command Center" : "Sign in"}</Link></Button>;
}

export default function Home() {
  const { theme, setTheme } = useTheme();
  useEffect(() => { document.title = "FraudShield: fraud monitoring for financial institutions"; }, []);
  const wrap = "mx-auto w-full max-w-[78rem] px-5 sm:px-8";
  const h2 = "max-w-[24ch] font-display text-[clamp(1.875rem,3.4vw,2.75rem)] leading-[1.08] font-extrabold tracking-tight";
  return (
    <div className="ambient min-h-dvh overflow-x-clip">
      <a href="#main" className="sr-only z-50 rounded-control bg-accent px-4 py-2 font-medium text-accent-ink focus:not-sr-only focus:fixed focus:top-3 focus:left-3">Skip to content</a>
      <header className="sticky top-0 z-30 border-b border-line bg-[var(--bar)] backdrop-blur-xl">
        <div className={cx(wrap, "flex h-16 items-center gap-2")}>
          <Link to="/" aria-label="FraudShield home"><Logo /></Link>
          <nav aria-label="Page sections" className="ml-8 hidden gap-1 md:flex">
            {[["#takeover", "How it works"], ["#scores", "Scoring"], ["#work", "For analysts"], ["#security", "Security"]].map(([href, name]) => <a key={href} href={href} className="rounded-control px-3 py-2 text-muted transition-colors hover:bg-elevated hover:text-ink">{name}</a>)}
          </nav>
          <span className="flex-1" />
          <IconButton label={theme === "dark" ? "Use light theme" : "Use dark theme"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>{theme === "dark" ? <Sun className="size-[1.125rem]" aria-hidden /> : <Moon className="size-[1.125rem]" aria-hidden />}</IconButton>
          <Entry />
        </div>
      </header>

      <main id="main">
        <section className={cx(wrap, "relative grid items-center lg:min-h-[calc(100dvh-4rem)] lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]")}>
          <div className="relative z-1 pt-14 pb-2 lg:py-16">
            <h1 className="font-display text-[clamp(2.75rem,6.2vw,5rem)] leading-[0.98] font-extrabold tracking-[-0.035em]">Fraud starts with one odd login</h1>
            <p className="mt-6 max-w-[46ch] text-[1.125rem] leading-relaxed text-muted">FraudShield watches sign-ins and transactions together, scores each one out of 100, and shows your analysts exactly why.</p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Entry large />
              <Button asChild className="h-12 px-6 text-section"><a href="#takeover">Follow an attack step by step<ArrowRight className="size-4 rotate-90" aria-hidden /></a></Button>
            </div>
          </div>
          <RiskOrbit counts={EXAMPLE} className="-mx-5 h-[22rem] sm:mx-0 sm:h-[28rem] lg:-mr-24 lg:h-[40rem]" />
        </section>

        <section id="takeover" className={cx(wrap, "scroll-mt-20 py-20")}>
          <h2 className={h2}>Ten minutes, from first login to missing money</h2>
          <p className="mt-4 mb-8 max-w-[64ch] text-section text-muted">This is an account takeover from our synthetic demo bank, with the scores the engine gave it. Choose a moment to see what FraudShield knew.</p>
          <Takeover />
        </section>

        <section id="scores" className={cx(wrap, "grid scroll-mt-20 items-center gap-10 py-20 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)] lg:gap-16")}>
          <div>
            <h2 className={h2}>Every score explains itself</h2>
            <p className="mt-4 text-section leading-relaxed text-muted">Ten detection rules feed seven weighted factors. Each alert lists the rules that fired, the values that set them off, and the points they added.</p>
            <p className="mt-4 text-section leading-relaxed text-muted">Two rules that notice the same thing count once. You set the thresholds and weights for your organization, and every change is logged.</p>
          </div>
          <div style={{ perspective: "1600px" }}>
            <img src="/home-alert.webp" width={1680} height={1214} loading="lazy" alt="A critical FraudShield alert scoring 85 out of 100, with each contributing factor and rule listed" className="rounded-card border border-line shadow-lg transition-transform duration-500 ease-out lg:[transform:rotateY(-14deg)_rotateX(5deg)] lg:hover:[transform:none]" />
          </div>
        </section>

        <section id="work" className={cx(wrap, "scroll-mt-20 py-20")}>
          <h2 className={h2}>From alert to finished report in one place</h2>
          <ol className="mt-10 grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
            {WORK.map(({ icon: Icon, title, text }) => (
              <li key={title} className="border-t-2 border-accent pt-5"><Icon className="size-6 text-accent-text" aria-hidden /><h3 className="mt-4 font-display text-[1.25rem] font-bold">{title}</h3><p className="mt-2 text-muted">{text}</p></li>
            ))}
          </ol>
        </section>

        <section id="security" className="scroll-mt-16 bg-[#0a1428] py-20 text-[#f8fafc]">
          <div className={cx(wrap, "grid gap-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]")}>
            <div><Fingerprint className="mb-6 size-10 text-[#22d3ee]" aria-hidden /><h2 className={h2}>Built for people who get audited</h2></div>
            <dl className="grid gap-x-10 gap-y-9 sm:grid-cols-2">
              {TRUST.map(({ icon: Icon, title, text }) => <div key={title}><dt className="flex items-center gap-2.5 text-section font-semibold"><Icon className="size-4.5 text-[#22d3ee]" aria-hidden />{title}</dt><dd className="mt-2 text-[#a9b8cf]">{text}</dd></div>)}
            </dl>
          </div>
        </section>

        <section className={cx(wrap, "flex flex-wrap items-center justify-between gap-8 py-20")}>
          <div><h2 className={h2}>Run the attack yourself</h2><p className="mt-4 max-w-[56ch] text-section text-muted">Sign in, open the simulator, and play an account takeover through the live detection pipeline.</p></div>
          <Entry large />
        </section>
      </main>
      <footer className="border-t border-line"><div className={cx(wrap, "flex flex-wrap items-center justify-between gap-x-10 gap-y-4 py-8")}><Logo /><p className="max-w-[70ch] text-meta text-muted">All data shown is synthetic. FraudShield does not move money or freeze accounts, and a risk score is a guide for triage, not a probability of fraud.</p></div></footer>
    </div>
  );
}
