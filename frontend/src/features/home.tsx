import { KeyRound, Lock, Moon, ScrollText, Sun, Users } from "lucide-react";
import { type CSSProperties, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/app/auth";
import { useTheme } from "@/app/theme";
import { AccessTable, Facts, Faq, Features, h2, HeroStage, lead, Pipeline, wrap } from "@/features/home-sections";
import type { AuthOptions } from "@/features/access-layout";
import { DemoButton } from "@/features/demo-button";
import { TAKEOVER, total } from "@/features/takeover";
import { Streams } from "@/ui/Streams";
import { Logo } from "@/layout/AppShell";
import { useGet } from "@/lib/hooks";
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

const TRUST = [
  { icon: Lock, title: "Separated in the database", text: "PostgreSQL row-level security keeps each organization's records apart, even if application code makes a mistake." },
  { icon: ScrollText, title: "Tamper-evident audit log", text: "Every entry is chained to the one before it. One click checks that nothing has been altered." },
  { icon: KeyRound, title: "No one-time codes, ever", text: "FraudShield records whether a code check passed. There is no field that could hold the code itself." },
  { icon: Users, title: "Access by role", text: "Admins, managers, analysts, auditors and viewers each see and change only what their role allows." },
];

function Entry({ large, light }: { large?: boolean; light?: boolean }) {
  const { state } = useAuth();
  const demo = useGet<AuthOptions>("/auth/options").data?.demo;
  const inside = state.status === "in";
  return <Button asChild variant={light ? "onBand" : demo && !inside ? "secondary" : "primary"} className={cx(large && "h-12 px-6 text-section")}><Link to={inside ? "/dashboard" : "/login"}>{inside ? "Open Command Center" : "Sign in"}</Link></Button>;
}

/** Shown only where the installation accepts new organizations. */
function Register() {
  const { state } = useAuth();
  const options = useGet<AuthOptions>("/auth/options");
  return state.status !== "in" && options.data?.registration ? <Button asChild variant="onBand" className="h-12 px-6 text-section"><Link to="/register">Register your organization</Link></Button> : null;
}

/** Shown only where the installation has an open demo. */
function Demo() {
  const { state } = useAuth();
  const options = useGet<AuthOptions>("/auth/options");
  const [error, setError] = useState<string | null>(null);
  if (state.status === "in" || !options.data?.demo) return null;
  return <><DemoButton variant="primary" className="h-12 px-6 text-section" onError={setError} />{error && <p role="alert" className="order-last basis-full">{error}</p>}</>;
}

const SECTIONS = [["#how", "How it works"], ["#takeover", "See an attack"], ["#features", "Features"], ["#security", "Security"], ["#questions", "Questions"]] as const;

export default function Home() {
  const { theme, setTheme } = useTheme();
  useEffect(() => { document.title = "FraudShield: fraud monitoring for financial institutions"; }, []);
  return (
    <div className="min-h-dvh overflow-x-clip bg-surface">
      <a href="#main" className="sr-only z-50 rounded-control bg-accent px-4 py-2 font-medium text-accent-ink focus:not-sr-only focus:fixed focus:top-3 focus:left-3">Skip to content</a>
      <header className="lift sticky top-0 z-30 border-b border-line bg-surface">
        <div className={cx(wrap, "flex h-16 items-center gap-2")}>
          <Link to="/" aria-label="FraudShield home"><Logo /></Link>
          <nav aria-label="Page sections" className="ml-8 hidden gap-1 md:flex">
            {SECTIONS.map(([href, name]) => <a key={href} href={href} className="rounded-control px-3 py-2 text-muted transition-colors hover:bg-elevated hover:text-ink">{name}</a>)}
          </nav>
          <span className="flex-1" />
          <IconButton label={theme === "dark" ? "Use light theme" : "Use dark theme"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>{theme === "dark" ? <Sun className="size-[1.125rem]" aria-hidden /> : <Moon className="size-[1.125rem]" aria-hidden />}</IconButton>
          <Entry />
        </div>
      </header>

      <main id="main">
        <section className="relative isolate overflow-x-clip bg-mint">
          <div className={cx(wrap, "pt-14 pb-12 text-center sm:pt-20")}>
            <h1 className="rise mx-auto max-w-[16ch] font-display text-[clamp(2.625rem,6vw,4.75rem)] leading-[1.02] font-bold tracking-[-0.035em]">Fraud starts with one odd login</h1>
            <p className="rise mx-auto mt-6 max-w-[56ch] text-[1.1875rem] leading-relaxed text-mint-muted [animation-delay:80ms]">FraudShield watches sign-ins and transactions together, scores each one out of 100, and shows your analysts exactly why.</p>
            <div className="rise mt-8 flex flex-wrap justify-center gap-3 [animation-delay:140ms]">
              <Demo />
              <Entry large />
              <Register />
              <Button asChild variant="ghost" className="h-12 px-6 text-section"><a href="#takeover">See a detected attack</a></Button>
            </div>
          </div>
          <div className="relative">
            <div aria-hidden className="absolute inset-x-0 top-20 bottom-0 -z-1 overflow-hidden bg-[image:var(--band)] [clip-path:polygon(0_7rem,100%_0,100%_100%,0_100%)]"><Streams /></div>
            <div className={cx(wrap, "rise [animation-delay:200ms] sm:px-14")}><HeroStage /></div>
            <div className={cx(wrap, "py-16 sm:py-20")}><Facts /></div>
          </div>
        </section>

        <section id="how" className={cx(wrap, "scroll-mt-16 py-20 sm:py-28")}>
          <h2 className={h2}>From raw event to a decision your team can defend</h2>
          <Pipeline />
        </section>

        <section id="takeover" className="scroll-mt-16 border-y border-line bg-bg py-20 sm:py-28"><div className={wrap}>
          <h2 className={h2}>Ten minutes, from first login to missing money</h2>
          <p className={cx(lead, "mb-10")}>This is an account takeover from our synthetic demo bank, with the scores the engine gave it. Choose a moment to see what FraudShield knew.</p>
          <Takeover />
        </div></section>

        <section id="features" className={cx(wrap, "scroll-mt-16 py-20 sm:py-28")}>
          <h2 className={h2}>Everything a fraud team needs in one place</h2>
          <p className={lead}>Detection, investigation, evidence and reporting share the same record, so nothing is retyped and nothing gets lost between tools.</p>
          <Features />
        </section>

        <section id="security" className="relative isolate scroll-mt-16 overflow-hidden bg-[image:var(--band)] py-20 text-white sm:py-28">
          <Streams className="-z-1" />
          <div className={wrap}>
            <h2 className={h2}>Built for people who get audited</h2>
            <dl className="mt-12 grid gap-x-10 gap-y-10 sm:grid-cols-2 lg:grid-cols-4">
              {TRUST.map(({ icon: Icon, title, text }) => <div key={title}><dt className="text-[1.0625rem] font-semibold"><Icon className="mb-4 size-11 rounded-xl bg-aqua p-2.5 text-deep" aria-hidden />{title}</dt><dd className="mt-2 text-on-band">{text}</dd></div>)}
            </dl>
            <div className="mt-14"><AccessTable /></div>
          </div>
        </section>

        <section id="questions" className={cx(wrap, "grid scroll-mt-16 gap-10 py-20 sm:py-28 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.7fr)]")}>
          <h2 className={h2}>Questions security teams ask first</h2>
          <Faq />
        </section>

        <section className="relative isolate overflow-hidden bg-[image:var(--band)] text-white">
          <Streams className="-z-1" />
          <div className={cx(wrap, "flex flex-wrap items-center justify-between gap-8 py-20")}>
            <div><h2 className={h2}>Run the attack yourself</h2><p className="mt-4 max-w-[52ch] text-[1.0625rem] text-on-band">Sign in, open the simulator, and play an account takeover through the live detection pipeline.</p></div>
            <div className="flex flex-wrap gap-3"><Register /><Entry large light /></div>
          </div>
        </section>
      </main>
      <footer className="bg-deep text-[#c3cff5]" style={{ "--accent": "#7df0d3" } as CSSProperties}>
        <div className={cx(wrap, "grid gap-10 py-14 md:grid-cols-[1.6fr_1fr_1fr]")}>
          <div><span className="inline-block text-white"><Logo /></span><p className="mt-4 max-w-[44ch]">Fraud monitoring and investigation for banks and payment companies.</p></div>
          <nav aria-label="Footer"><p className="font-semibold text-white">Explore</p><ul className="mt-3 space-y-2.5">{SECTIONS.map(([href, name]) => <li key={href}><a href={href} className="hover:text-white">{name}</a></li>)}</ul></nav>
          <div><p className="font-semibold text-white">Product</p><ul className="mt-3 space-y-2.5">{[["/dashboard", "Command Center"], ["/alerts", "Alerts"], ["/simulator", "Simulator"], ["/reports", "Reports"]].map(([to, name]) => <li key={to}><Link to={to!} className="hover:text-white">{name}</Link></li>)}</ul></div>
        </div>
        <div className="border-t border-white/12"><p className={cx(wrap, "py-6 text-meta")}>All data shown is synthetic. FraudShield does not move money or freeze accounts, and a risk score is a guide for triage, not a probability of fraud.</p></div>
      </footer>
    </div>
  );
}
