import { zodResolver } from "@hookform/resolvers/zod";
import { Eye, EyeOff } from "lucide-react";
import { type CSSProperties, useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router";
import { z } from "zod";
import { useAuth } from "@/app/auth";
import { TAKEOVER, total } from "@/features/takeover";
import { Logo } from "@/layout/AppShell";
import { ApiError } from "@/lib/api";
import { Button, Field, Input } from "@/ui/primitives";

const schema = z.object({ email: z.email("Enter a valid email address"), password: z.string().min(1, "Enter your password") });

export default function Login() {
  const { login, state } = useAuth();
  const [show, setShow] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState } = useForm({ resolver: zodResolver(schema), defaultValues: { email: "", password: "" } });
  const submit = handleSubmit(async (v) => {
    setError(null);
    try { await login(v.email, v.password); } catch (e) {
      const wait = e instanceof ApiError ? (e.details as { retry_after?: number } | null)?.retry_after : undefined;
      setError(e instanceof ApiError ? `${e.message}.${wait ? ` Try again in ${wait > 90 ? `${Math.ceil(wait / 60)} minutes` : `${wait} seconds`}.` : ""}`.replace("..", ".") : "Sign-in failed. Try again.");
    }
  });
  return (
    <div className="relative grid min-h-dvh bg-surface lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <aside className="hidden flex-col justify-between gap-12 bg-[#0b2146] p-12 text-[#f8fafc] lg:flex xl:p-16">
        <Link to="/" aria-label="FraudShield home" className="self-start" style={{ "--accent": "#22d3ee" } as CSSProperties}><Logo /></Link>
        <div className="max-w-xl">
          <p className="font-display text-[clamp(2rem,3vw,2.75rem)] leading-[1.1] font-bold tracking-[-0.02em]">Detect. Investigate. Protect.</p>
          <p className="mt-4 max-w-[52ch] text-section text-[#b6c5de]">Ten minutes of one account takeover, from the demo bank, with the score FraudShield gave each step.</p>
          <table className="mt-8 w-full text-left">
            <thead className="sr-only"><tr><th>Time</th><th>Event</th><th>Risk score</th></tr></thead>
            <tbody>{TAKEOVER.map((m) => (
              <tr key={m.time} className="border-t border-white/15 last:font-semibold">
                <td className="num w-16 py-3 text-[#b6c5de]">{m.time}</td><td className="py-3">{m.title}</td><td className="num py-3 text-right">{m.level ? total(m) : "Not scored"}</td>
              </tr>))}</tbody>
          </table>
        </div>
        <p className="text-meta text-[#b6c5de]">All data shown is synthetic.</p>
      </aside>
      <main className="flex flex-col px-5 py-8 sm:px-10 lg:py-10">
        <Link to="/" aria-label="FraudShield home" className="self-start lg:hidden"><Logo /></Link>
        <div className="m-auto w-full max-w-sm py-10">
          <h1 className="text-title font-extrabold tracking-tight">Sign in</h1>
          <p className="mt-1 text-muted">Use the account your organization gave you.</p>
          {state.status === "out" && state.expired && !error && <p role="status" className="mt-5 rounded-control border border-warning/40 bg-warning/10 px-4 py-3">Your session ended. Sign in to continue.</p>}
          {error && <p role="alert" className="mt-5 rounded-control border border-critical/40 bg-critical/10 px-4 py-3">{error}</p>}
          <form onSubmit={submit} noValidate className="mt-6 space-y-4">
            <Field label="Email" error={formState.errors.email?.message}>{(a) => <Input type="email" autoComplete="username" autoFocus {...a} {...register("email")} />}</Field>
            <Field label="Password" error={formState.errors.password?.message}>
              {(a) => (
                <span className="relative block">
                  <Input type={show ? "text" : "password"} autoComplete="current-password" className="pr-10" {...a} {...register("password")} />
                  <button type="button" className="absolute top-1/2 right-3 -translate-y-1/2 text-muted hover:text-ink" aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)}>{show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}</button>
                </span>
              )}
            </Field>
            <Button type="submit" variant="primary" className="h-11 w-full" loading={formState.isSubmitting}>Sign in</Button>
          </form>
        </div>
      </main>
    </div>
  );
}
