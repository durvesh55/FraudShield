import { FileCheck2, FileText, KeyRound, Lock, Moon, ScrollText, SearchCheck, Siren, Sun, Users } from "lucide-react";
import { type CSSProperties, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/app/auth";
import { useTheme } from "@/app/theme";
import { TAKEOVER, total } from "@/features/takeover";
import { Logo } from "@/layout/AppShell";
import { Button, cx, IconButton, LEVEL_VAR, SeverityBadge } from "@/ui/primitives";

const LINES: [score: number, name: string][] = [[80, "Critical"], [60, "High"], [30, "Medium"]];
/** Score at each moment, placed by clock time. Decorative: the steps and figures beside it say the same in text. */
function ScoreChart({ at, playing, onPick }: { at: number; playing: boolean; onPick: (i: number) => void }) {
  return (
    <div aria-hidden className="relative mr-14 h-64">
      {LINES.map(([y, name]) => <div key={y} className="absolute inset-x-0 border-t border-dashed border-line" style={{ bottom: `${y}%` }}><span className="absolute left-full -translate-y-1/2 pl-2 text-caption text-muted">{name}</span></div>)}
      <div className="absolute inset-x-0 bottom-0 border-t border-control" />
      <div className="absolute inset-y-0 right-6 left-6">
        {TAKEOVER.map((m, i) => {
          const hidden = playing && i > at, score = total(m), color = m.level ? LEVEL_VAR[m.level] : "var(--muted)";
          return (
            <div key={m.time} onClick={() => onPick(i)} className="absolute inset-y-0 w-7 -translate-x-1/2 cursor-pointer sm:w-10" style={{ left: `${m.minute * 10}%` }}>
              <div className={cx("absolute inset-x-1.5 bottom-0 flex flex-col-reverse gap-px transition-[height,opacity] duration-500 ease-out", i !== at && "opacity-35")} style={{ height: hidden ? 0 : `${score || 1.5}%` }}>
                {(m.parts.length ? m.parts : [["", 1] as const]).map(([name, points]) => <span key={name} className="min-h-0" style={{ flex: points, background: color }} />)}
              </div>
              <span className={cx("num absolute inset-x-0 text-center text-meta transition-opacity duration-300", hidden && "opacity-0", i === at ? "font-semibold" : "text-muted")} style={{ bottom: `calc(${score || 1.5}% + 0.25rem)` }}>{score || ""}</span>
              <span className={cx("num absolute top-full pt-2 text-caption", i === 1 ? "left-3" : "left-1/2 -translate-x-1/2", i === at ? "font-semibold" : "text-muted")}>{i === 1 ? "" : m.time}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Takeover() {
  const [at, setAt] = useState(TAKEOVER.length - 1);
  const [playing, setPlaying] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const played = useRef(false);
  const step = TAKEOVER[at]!;
  const pick = (i: number) => { played.current = true; setPlaying(false); setAt(i); };
  // Plays once, the first time it is mostly on screen. Any click takes over; reduced motion skips it.
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const seen = new IntersectionObserver(([e]) => {
      if (!e?.isIntersecting || played.current) return;
      played.current = true; setAt(0); setPlaying(true);
    }, { threshold: 0.55 });
    seen.observe(box.current!);
    return () => seen.disconnect();
  }, []);
  useEffect(() => {
    if (!playing) return;
    const t = setTimeout(() => (at < TAKEOVER.length - 1 ? setAt(at + 1) : setPlaying(false)), 950);
    return () => clearTimeout(t);
  }, [playing, at]);
  return (
    <div ref={box} className="grid overflow-hidden rounded-xl border border-line bg-surface lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
      <ol className="border-b border-line lg:border-r lg:border-b-0">
        {TAKEOVER.map((s, i) => (
          <li key={s.time} className="border-b border-line last:border-b-0">
            <button type="button" aria-pressed={i === at} onClick={() => pick(i)} className={cx("flex w-full gap-4 border-l-3 px-5 py-4 text-left transition-colors", i === at ? "border-l-accent bg-elevated" : "border-l-transparent hover:bg-elevated")}>
              <span className={cx("num font-medium", i === at ? "text-accent-text" : "text-muted")}>{s.time}</span>
              <span className="min-w-0"><span className="block font-semibold">{s.title}</span><span className={cx("grid transition-[grid-template-rows,opacity,visibility] duration-300 ease-out", i === at ? "grid-rows-[1fr]" : "invisible grid-rows-[0fr] opacity-0")}><span className="overflow-hidden text-muted"><span className="block pt-1">{s.text}</span></span></span></span>
            </button>
          </li>
        ))}
      </ol>
      <div className="p-5 sm:p-8">
        <ScoreChart at={at} playing={playing} onPick={pick} />
        <div aria-live={playing ? "off" : "polite"} className="mt-14 grid gap-x-10 gap-y-4 sm:min-h-32 sm:grid-cols-[auto_1fr]">
          {step.level ? <>
            <div><p className="font-display text-[3.25rem] leading-none font-bold tracking-tight">{total(step)}</p><p className="mt-3"><SeverityBadge level={step.level} /></p></div>
            <ul className="grid content-start gap-x-8 sm:grid-cols-2">{step.parts.map(([name, points]) => <li key={name} className="flex justify-between gap-3 border-b border-line py-2"><span>{name}</span><span className="num font-semibold">+{points}</span></li>)}</ul></>
            : <div className="sm:col-span-2"><p className="font-display text-[1.5rem] font-bold">Not scored</p><p className="mt-2 text-muted">Kept as context for later events on this account.</p></div>}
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
  const h2 = "max-w-[24ch] font-display text-[clamp(1.75rem,3vw,2.375rem)] leading-[1.15] font-bold tracking-[-0.02em]";
  return (
    <div className="min-h-dvh overflow-x-clip bg-surface">
      <a href="#main" className="sr-only z-50 rounded-control bg-accent px-4 py-2 font-medium text-accent-ink focus:not-sr-only focus:fixed focus:top-3 focus:left-3">Skip to content</a>
      <header className="lift sticky top-0 z-30 border-b border-line bg-surface">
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
        <section className="relative">
          <div className={cx(wrap, "grid items-end gap-x-16 gap-y-6 pt-14 pb-12 sm:pt-20 sm:pb-14 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]")}>
            <h1 className="rise font-display text-[clamp(2.375rem,4.8vw,3.75rem)] leading-[1.05] font-bold tracking-[-0.03em]">Fraud starts with one odd login</h1>
            <div className="rise [animation-delay:80ms]">
              <p className="max-w-[50ch] text-[1.125rem] leading-relaxed text-muted">FraudShield watches sign-ins and transactions together, scores each one out of 100, and shows your analysts exactly why.</p>
              <div className="mt-6 flex flex-wrap gap-3">
                <Entry large />
                <Button asChild className="h-12 px-6 text-section"><a href="#takeover">See a detected attack</a></Button>
              </div>
            </div>
          </div>
          <div className="relative">
            <div aria-hidden className="absolute inset-x-0 top-24 bottom-0 bg-[#0b2146]" />
            <div className={cx(wrap, "relative pb-14 sm:pb-20")}>
              <div className="rise [animation-delay:160ms]"><div className="stand overflow-hidden rounded-xl border border-line shadow-lg">
                <img src="/home-queue.webp" width={2160} height={1290} fetchPriority="high" alt="The FraudShield alert queue, listing each alert with its severity, score, customer and the rules that fired" className="w-full max-sm:w-[190%] max-sm:max-w-none max-sm:-translate-x-[9%]" />
              </div></div>
            </div>
          </div>
        </section>

        <section id="takeover" className={cx(wrap, "scroll-mt-16 py-16 sm:py-24")}>
          <h2 className={h2}>Ten minutes, from first login to missing money</h2>
          <p className="mt-4 mb-8 max-w-[64ch] text-section text-muted">This is an account takeover from our synthetic demo bank, with the scores the engine gave it. Choose a moment to see what FraudShield knew.</p>
          <Takeover />
        </section>

        <section id="scores" className={cx(wrap, "grid scroll-mt-16 items-center gap-10 pb-16 sm:pb-24 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)] lg:gap-16")}>
          <div>
            <h2 className={h2}>Every score explains itself</h2>
            <p className="mt-4 text-section leading-relaxed text-muted">Ten detection rules feed seven weighted factors. Each alert lists the rules that fired, the values that set them off, and the points they added.</p>
            <p className="mt-4 text-section leading-relaxed text-muted">Two rules that notice the same thing count once. You set the thresholds and weights for your organization, and every change is logged.</p>
          </div>
          <div>
            <img src="/home-alert.webp" width={1680} height={1254} loading="lazy" alt="A critical FraudShield alert scoring 85 out of 100, with each contributing factor and rule listed" className="settle rounded-xl border border-line shadow-lg" />
          </div>
        </section>

        <section id="work" className={cx(wrap, "scroll-mt-16 py-16 sm:py-24")}>
          <h2 className={h2}>From alert to finished report in one place</h2>
          <ol className="mt-10 grid gap-x-8 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
            {WORK.map(({ icon: Icon, title, text }, n) => (
              <li key={title} className="relative border-t border-line pt-5"><span aria-hidden className="trace absolute -top-px left-0 h-0.5 w-full bg-accent" style={{ "--n": n } as CSSProperties} /><Icon className="size-6 text-accent-text" aria-hidden /><h3 className="mt-4 font-display text-[1.25rem] font-bold">{title}</h3><p className="mt-2 text-muted">{text}</p></li>
            ))}
          </ol>
        </section>

        <section id="security" className="scroll-mt-16 bg-[#0b2146] py-20 text-[#f8fafc]">
          <div className={cx(wrap, "grid gap-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]")}>
            <div><h2 className={h2}>Built for people who get audited</h2></div>
            <dl className="grid gap-x-10 gap-y-9 sm:grid-cols-2">
              {TRUST.map(({ icon: Icon, title, text }) => <div key={title}><dt className="flex items-center gap-2.5 text-section font-semibold"><Icon className="size-4.5 text-[#22d3ee]" aria-hidden />{title}</dt><dd className="mt-2 text-[#b6c5de]">{text}</dd></div>)}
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
