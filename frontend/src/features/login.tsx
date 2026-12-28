import { zodResolver } from "@hookform/resolvers/zod";
import { type FormEvent, useState } from "react";
import { useForm } from "react-hook-form";
import { useLocation } from "react-router";
import { z } from "zod";
import { useAuth } from "@/app/auth";
import { AccessLayout, type AuthOptions, errorText, PasswordInput, Problem } from "@/features/access-layout";
import { DemoButton } from "@/features/demo-button";
import { ApiError } from "@/lib/api";
import { useGet } from "@/lib/hooks";
import { Button, Field, Input, TextLink } from "@/ui/primitives";

const schema = z.object({ email: z.email("Enter a valid email address"), password: z.string().min(1, "Enter your password") });

export default function Login() {
  const { login, state } = useAuth();
  const [challenge, setChallenge] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const options = useGet<AuthOptions>("/auth/options");
  const reset = (useLocation().state as { passwordReset?: boolean } | null)?.passwordReset;
  const { register, handleSubmit, resetField, formState } = useForm({ resolver: zodResolver(schema), defaultValues: { email: "", password: "" } });
  const submit = handleSubmit(async (v) => {
    setError(null);
    try { setChallenge(await login(v.email, v.password)); } catch (e) { setError(errorText(e)); }
  });
  if (challenge) return <CodeStep challenge={challenge} onRestart={(why) => { setChallenge(null); setError(why ?? null); resetField("password"); }} />;
  return (
    <AccessLayout title="Sign in" intro="Use your work email address.">
      {reset && !error && <p role="status" className="mt-5 rounded-control border border-success/40 bg-success/10 px-4 py-3">Your password has changed. Sign in with the new one.</p>}
      {state.status === "out" && state.expired && !error && <p role="status" className="mt-5 rounded-control border border-warning/40 bg-warning/10 px-4 py-3">Your session ended. Sign in to continue.</p>}
      {error && <Problem>{error}</Problem>}
      {options.data?.demo && (
        <div className="mt-6 border-b border-line pb-6">
          <DemoButton variant="primary" className="h-11 w-full" onError={setError} />
          <p className="mt-3 text-muted">No account needed. You can open everything a viewer sees, but not change it. All data is simulated.</p>
        </div>
      )}
      <form onSubmit={submit} noValidate className="mt-6 space-y-4">
        <Field label="Email" error={formState.errors.email?.message}>{(a) => <Input type="email" autoComplete="username" autoFocus {...a} {...register("email")} />}</Field>
        <Field label="Password" error={formState.errors.password?.message}>{(a) => <PasswordInput autoComplete="current-password" {...a} {...register("password")} />}</Field>
        <Button type="submit" variant={options.data?.demo ? "secondary" : "primary"} className="h-11 w-full" loading={formState.isSubmitting}>Sign in</Button>
      </form>
      {options.data && (
        <div className="mt-6 space-y-3">
          <p>{options.data.password_reset ? <TextLink to="/forgot-password">Forgot your password?</TextLink> : <span className="text-muted">Forgot your password? Ask your organization's administrator.</span>}</p>
          {options.data.registration && <p className="border-t border-line pt-4 text-muted">New to FraudShield? <TextLink to="/register">Register your organization</TextLink></p>}
        </div>
      )}
    </AccessLayout>
  );
}

function CodeStep({ challenge, onRestart }: { challenge: string; onRestart: (why?: string) => void }) {
  const { loginWithCode } = useAuth();
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (ev: FormEvent) => {
    ev.preventDefault();
    setBusy(true); setError(null);
    try { await loginWithCode(challenge, code); } catch (e) {
      if (e instanceof ApiError && e.code === "challenge_expired") { onRestart(errorText(e)); return; }
      setError(errorText(e)); setCode(""); setBusy(false);
    }
  };
  return (
    <AccessLayout title="Two-factor sign-in" intro={recovery ? "Enter one of the recovery codes you saved. Each works once." : "Enter the 6-digit code from your authenticator app."}>
      {error && <Problem>{error}</Problem>}
      <form onSubmit={submit} className="mt-6 space-y-4">
        <Field key={String(recovery)} label={recovery ? "Recovery code" : "Code"}>{(a) => recovery
          ? <Input {...a} autoFocus required autoComplete="off" spellCheck={false} maxLength={24} className="font-mono" value={code} onChange={(e) => setCode(e.target.value)} />
          : <Input {...a} autoFocus required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,7}" maxLength={7} className="num text-section tracking-[0.3em]" value={code} onChange={(e) => setCode(e.target.value)} />}</Field>
        <Button type="submit" variant="primary" className="h-11 w-full" loading={busy} disabled={code.replace(/[^A-Za-z0-9]/g, "").length < 6}>Continue</Button>
      </form>
      <div className="mt-5 flex flex-wrap gap-2"><Button variant="ghost" size="sm" onClick={() => { setRecovery(!recovery); setCode(""); setError(null); }}>{recovery ? "Use my authenticator app" : "Use a recovery code"}</Button><Button variant="ghost" size="sm" onClick={() => onRestart()}>Back to sign in</Button></div>
    </AccessLayout>
  );
}
