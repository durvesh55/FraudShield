import { zodResolver } from "@hookform/resolvers/zod";
import { Eye, EyeOff } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router";
import { z } from "zod";
import { useAuth } from "@/app/auth";
import { Logo } from "@/layout/AppShell";
import { ApiError } from "@/lib/api";
import { RiskOrbit } from "@/scene/RiskOrbit";
import { Button, Field, Input } from "@/ui/primitives";

const schema = z.object({ email: z.email("Enter a valid email address"), password: z.string().min(1, "Enter your password") });

/** Example mix for the picture on this page. No customer data is available before sign-in. */
const EXAMPLE = { LOW: 150, MEDIUM: 9, HIGH: 4, CRITICAL: 2 };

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
    <div className="ambient relative grid min-h-dvh lg:grid-cols-[3fr_minmax(27rem,2fr)]">
      <aside className="relative hidden overflow-hidden lg:block">
        <RiskOrbit counts={EXAMPLE} className="absolute! inset-0" />
        <div className="pointer-events-none absolute inset-x-0 top-0 p-10"><Link to="/" aria-label="FraudShield home" className="pointer-events-auto inline-block"><Logo /></Link></div>
        <div className="pointer-events-none absolute inset-x-0 bottom-0 p-10">
          <p className="font-display text-[clamp(2.25rem,3.6vw,3.75rem)] leading-[1.02] font-extrabold tracking-tight">Detect. Investigate. Protect.</p>
          <p className="mt-4 max-w-[54ch] text-muted">Every transaction is scored as it happens. The riskier it is, the closer it comes to the shield, and the sooner your team sees it.</p>
        </div>
      </aside>
      <main className="flex flex-col px-5 py-8 sm:px-10 lg:py-10">
        <Link to="/" aria-label="FraudShield home" className="self-start lg:hidden"><Logo /></Link>
        <div className="panel m-auto w-full max-w-md p-7 sm:p-9">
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
