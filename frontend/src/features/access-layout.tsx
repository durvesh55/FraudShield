import { Eye, EyeOff } from "lucide-react";
import { type ComponentProps, type CSSProperties, type ReactNode, useState } from "react";
import { Link } from "react-router";
import { TAKEOVER, total } from "@/features/takeover";
import { Logo } from "@/layout/AppShell";
import { ApiError } from "@/lib/api";
import { Input } from "@/ui/primitives";
import { Streams } from "@/ui/Streams";

export interface AuthOptions { password_reset: boolean; registration: boolean; mail_to_folder: boolean; demo: boolean }

export function errorText(e: unknown): string {
  if (!(e instanceof ApiError)) return "Something went wrong. Try again.";
  const wait = (e.details as { retry_after?: number } | null)?.retry_after;
  return `${e.message}.${wait ? ` Try again in ${wait > 90 ? `${Math.ceil(wait / 60)} minutes` : `${wait} seconds`}.` : ""}`.replace("..", ".");
}

export function PasswordInput(p: ComponentProps<"input">) {
  const [show, setShow] = useState(false);
  return (
    <span className="relative block">
      <Input {...p} type={show ? "text" : "password"} className="pr-10" />
      <button type="button" className="absolute top-1/2 right-3 -translate-y-1/2 text-muted hover:text-ink" aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)}>{show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}</button>
    </span>
  );
}

export const Problem = ({ children }: { children: ReactNode }) => <p role="alert" className="mt-5 rounded-control border border-critical/40 bg-critical/10 px-4 py-3">{children}</p>;

/** Sign-in and everything around it share one frame. */
export function AccessLayout({ title, intro, children }: { title: string; intro: ReactNode; children: ReactNode }) {
  return (
    <div className="relative grid min-h-dvh bg-surface lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <aside className="relative isolate hidden flex-col justify-between gap-12 overflow-hidden bg-[image:var(--band)] p-12 text-white lg:flex xl:p-16">
        <Streams className="-z-1" />
        <Link to="/" aria-label="FraudShield home" className="self-start" style={{ "--accent": "#7df0d3" } as CSSProperties}><Logo /></Link>
        <div className="max-w-xl">
          <p className="font-display text-[clamp(2rem,3vw,2.75rem)] leading-[1.1] font-bold tracking-[-0.02em]">Detect. Investigate. Protect.</p>
          <p className="mt-4 max-w-[52ch] text-section text-on-band">Ten minutes of one account takeover, from the demo bank, with the score FraudShield gave each step.</p>
          <table className="mt-8 w-full text-left">
            <thead className="sr-only"><tr><th>Time</th><th>Event</th><th>Risk score</th></tr></thead>
            <tbody>{TAKEOVER.map((m) => (
              <tr key={m.time} className="border-t border-white/25 last:font-semibold">
                <td className="num w-16 py-3 text-on-band">{m.time}</td><td className="py-3">{m.title}</td><td className="num py-3 text-right">{m.level ? total(m) : "Not scored"}</td>
              </tr>))}</tbody>
          </table>
        </div>
        <p className="text-meta text-on-band">All data shown is synthetic.</p>
      </aside>
      <main className="flex flex-col px-5 py-8 sm:px-10 lg:py-10">
        <Link to="/" aria-label="FraudShield home" className="self-start lg:hidden"><Logo /></Link>
        <div className="m-auto w-full max-w-sm py-10">
          <h1 className="text-title font-extrabold tracking-tight">{title}</h1>
          <p className="mt-1 text-muted">{intro}</p>
          {children}
        </div>
      </main>
    </div>
  );
}
