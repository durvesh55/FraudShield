import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useNavigate } from "react-router";
import { z } from "zod";
import { useAuth } from "@/app/auth";
import { AccessLayout, type AuthOptions, errorText, PasswordInput, Problem } from "@/features/access-layout";
import { api, ApiError } from "@/lib/api";
import { useGet } from "@/lib/hooks";
import { newPassword } from "@/lib/password";
import type { TokenResponse } from "@/lib/types";
import { Button, Field, Input, TextLink } from "@/ui/primitives";

const Back = () => <p className="mt-6"><TextLink to="/login">Back to sign in</TextLink></p>;

function Sent({ title, children }: { title: string; children: ReactNode }) {
  const options = useGet<AuthOptions>("/auth/options");
  return (
    <AccessLayout title={title} intro={children}>
      <p className="mt-4 text-muted">Nothing after a few minutes? Check your spam folder. An address can be sent three messages an hour.</p>
      {options.data?.mail_to_folder && <p className="mt-5 rounded-control border border-line bg-elevated px-4 py-3">This server has no email set up, so the message was saved on it instead. Open the newest file in <span className="font-mono text-meta">backend/data/outbox</span> and follow its link.</p>}
      <Back />
    </AccessLayout>
  );
}

export function ForgotPassword() {
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState } = useForm({ resolver: zodResolver(z.object({ email: z.email("Enter a valid email address") })), defaultValues: { email: "" } });
  const submit = handleSubmit(async ({ email }) => { setError(null); try { await api.post("/auth/forgot-password", { email }); setSent(email); } catch (e) { setError(errorText(e)); } });
  if (sent) return <Sent title="Check your email">If {sent} has an account, we sent it a link to choose a new password. The link works once, for 30 minutes.</Sent>;
  return (
    <AccessLayout title="Reset your password" intro="We will email you a link to choose a new one.">
      {error && <Problem>{error}</Problem>}
      <form onSubmit={submit} noValidate className="mt-6 space-y-4">
        <Field label="Email" error={formState.errors.email?.message}>{(a) => <Input type="email" autoComplete="username" autoFocus {...a} {...register("email")} />}</Field>
        <Button type="submit" variant="primary" className="h-11 w-full" loading={formState.isSubmitting}>Email me a link</Button>
      </form>
      <Back />
    </AccessLayout>
  );
}

const org = z.object({ organization_name: z.string().trim().min(2, "Enter your organization's name").max(200), full_name: z.string().trim().min(2, "Enter your name").max(200), email: z.email("Enter a valid email address") });
export function Register() {
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const options = useGet<AuthOptions>("/auth/options");
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm({ resolver: zodResolver(org), defaultValues: { organization_name: "", full_name: "", email: "" } });
  const submit = handleSubmit(async (v) => { setError(null); try { await api.post("/auth/register", { ...v, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }); setSent(v.email); } catch (e) { setError(errorText(e)); } });
  if (sent) return <Sent title="Check your email">We sent a link to {sent}. Follow it to choose a password and create your organization. It works once, for 24 hours.</Sent>;
  if (options.data && !options.data.registration) return <AccessLayout title="Registration is closed" intro="New organizations on this installation are created by its operator. Contact them to join."><Back /></AccessLayout>;
  return (
    <AccessLayout title="Register your organization" intro="You become its first administrator and can add your team afterwards.">
      {error && <Problem>{error}</Problem>}
      <form onSubmit={submit} noValidate className="mt-6 space-y-4">
        <Field label="Organization name" error={errors.organization_name?.message}>{(a) => <Input autoComplete="organization" autoFocus {...a} {...register("organization_name")} />}</Field>
        <Field label="Your name" error={errors.full_name?.message}>{(a) => <Input autoComplete="name" {...a} {...register("full_name")} />}</Field>
        <Field label="Work email" error={errors.email?.message}>{(a) => <Input type="email" autoComplete="email" {...a} {...register("email")} />}</Field>
        <Button type="submit" variant="primary" className="h-11 w-full" loading={isSubmitting}>Continue</Button>
      </form>
      <p className="mt-6 text-muted">Already have an account? <TextLink to="/login">Sign in</TextLink></p>
    </AccessLayout>
  );
}

/** Every emailed link ends here. The token arrives after the # and is removed from the address bar at once. */
function ChoosePassword({ title, intro, action, retry, onSubmit }: { title: string; intro: ReactNode | ((token: string) => ReactNode); action: string; retry: ReactNode; onSubmit: (token: string, password: string) => Promise<void> }) {
  const [token] = useState(() => window.location.hash.slice(1));
  const [error, setError] = useState<string | null>(null);
  const [dead, setDead] = useState(!token);
  useEffect(() => { window.history.replaceState(window.history.state, "", window.location.pathname); }, []);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm({ resolver: zodResolver(newPassword), defaultValues: { password: "", confirm: "" } });
  const submit = handleSubmit(async (v) => {
    setError(null);
    try { await onSubmit(token, v.password); } catch (e) { if (e instanceof ApiError && e.code === "link_expired") setDead(true); else setError(errorText(e)); }
  });
  if (dead) return <AccessLayout title="This link no longer works" intro="It has expired, was already used, or a newer one replaced it.">{retry}<Back /></AccessLayout>;
  return (
    <AccessLayout title={title} intro={typeof intro === "function" ? intro(token) : intro}>
      {error && <Problem>{error}</Problem>}
      <form onSubmit={submit} noValidate className="mt-6 space-y-4">
        <Field label="New password" error={errors.password?.message} hint="At least 12 characters, mixing three of: lowercase, uppercase, digits, symbols">{(a) => <PasswordInput autoComplete="new-password" autoFocus {...a} {...register("password")} />}</Field>
        <Field label="Repeat new password" error={errors.confirm?.message}>{(a) => <Input type="password" autoComplete="new-password" {...a} {...register("confirm")} />}</Field>
        <Button type="submit" variant="primary" className="h-11 w-full" loading={isSubmitting}>{action}</Button>
      </form>
    </AccessLayout>
  );
}

const Again = ({ to, children }: { to: string; children: ReactNode }) => <p className="mt-6"><TextLink to={to}>{children}</TextLink></p>;

export function ResetPassword() {
  const navigate = useNavigate();
  return <ChoosePassword title="Choose a new password" intro="This signs you out on every device." action="Change password" retry={<Again to="/forgot-password">Ask for a new link</Again>}
    onSubmit={async (token, password) => { await api.post("/auth/reset-password", { token, password }); void navigate("/login", { state: { passwordReset: true } }); }} />;
}
export function ConfirmRegistration() {
  const { adopt } = useAuth();
  const navigate = useNavigate();
  return <ChoosePassword title="Choose your password" intro="Your organization is created as soon as you finish." action="Create organization" retry={<Again to="/register">Register again</Again>}
    onSubmit={async (token, password) => { adopt(await api.post<TokenResponse>("/auth/register/confirm", { token, password })); void navigate("/organizations"); }} />;
}

function Offer({ token }: { token: string }) {
  const q = useQuery({ queryKey: ["invitation"], queryFn: () => api.post<{ organization_name: string; role_name: string; email: string }>("/auth/invitation", { token }), retry: false, staleTime: Infinity, gcTime: 0 });
  if (q.error) return <>{errorText(q.error)}</>;
  return q.data ? <>You are joining {q.data.organization_name} as {q.data.role_name}, with {q.data.email}.</> : <>Checking your invitation.</>;
}
export function AcceptInvitation() {
  const { adopt } = useAuth();
  const navigate = useNavigate();
  return <ChoosePassword title="Accept your invitation" intro={(token) => <Offer token={token} />} action="Join" retry={<p className="mt-6 text-muted">Ask the person who invited you for a new invitation.</p>}
    onSubmit={async (token, password) => { adopt(await api.post<TokenResponse>("/auth/invitation/accept", { token, password })); void navigate("/dashboard"); }} />;
}
