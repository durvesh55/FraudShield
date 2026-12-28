import { zodResolver } from "@hookform/resolvers/zod";
import { LogOut, UserPlus } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useAuth } from "@/app/auth";
import { useTheme } from "@/app/theme";
import { api } from "@/lib/api";
import { dateOnly, label } from "@/lib/format";
import { useAction, useGet } from "@/lib/hooks";
import { password } from "@/lib/password";
import type { Health, Invitation, Me, Member, Organization, Role, RoleCode, Session, TokenResponse } from "@/lib/types";
import { ConfirmDialog, Dialog, DialogActions, Tabs } from "@/ui/overlays";
import { Avatar, Badge, Button, Card, cx, Facts, Field, Input, PageHeader, Query, Select, Switch, TextLink } from "@/ui/primitives";
import { useUrlState } from "@/ui/table";
import type { AuthOptions } from "./access-layout";
import { AccountsCard } from "./accounts-card";
import { ApiKeysCard } from "./api-keys-card";
import { Time } from "./shared";
import { TwoFactorCard } from "./two-factor";

const userSchema = z.object({ full_name: z.string().trim().min(2, "Enter the person's name"), email: z.email("Enter a valid email address"), role: z.string().min(1) });
const PERMISSION_GROUPS = (p: string[]) => Object.entries(Object.groupBy(p, (x) => x.split(":")[0]!)).map(([k, v]) => `${label(k)} (${v!.map((x) => x.split(":")[1]).join(", ")})`);

export function Users() {
  const { me, can } = useAuth();
  const url = useUrlState();
  const manage = can("users:manage");
  const members = useGet<Member[]>("/users");
  const roles = useGet<Role[]>("/users/roles");
  const [adding, setAdding] = useState(false);
  const [target, setTarget] = useState<Member | null>(null);
  const update = useAction(({ id, ...body }: { id: string; role?: RoleCode; is_active?: boolean }) => api.patch<Member>(`/users/${id}`, body), { success: (m) => `${m.full_name} updated`, onSuccess: () => setTarget(null) });
  const options = (roles.data ?? []).map((r) => ({ value: r.code, label: r.name }));
  return (
    <>
      <PageHeader title="Users & Roles" description={manage ? "Changes take effect immediately, even for people who are signed in." : "People with access to this organization."} actions={manage && <Button variant="primary" onClick={() => setAdding(true)}><UserPlus className="size-4" aria-hidden />Invite user</Button>} />
      <Tabs label="Users and roles" value={url.get("tab") || "people"} onChange={(v) => url.set({ tab: v === "people" ? undefined : v })} tabs={[
        { value: "people", label: "People", content: <><Query q={members}>{(rows) => <Card flush><ul className="divide-y divide-line">{rows.map((m) => (
          <li key={m.id} className={cx("flex flex-wrap items-center gap-x-4 gap-y-3 px-5 py-3.5", !m.is_active && "bg-bg/40")}>
            <Avatar name={m.full_name} size="md" />
            <div className="min-w-44 flex-1"><p className="font-medium">{m.full_name}{m.id === me.id && <span className="ml-1.5 font-normal text-muted">(you)</span>}</p><p className="text-meta break-all text-muted">{m.email}</p></div>
            <p className="w-40 text-meta text-muted">{m.last_login_at ? <>Signed in <Time iso={m.last_login_at} ago /></> : "Never signed in"}</p>
            {m.is_active && !m.mfa_enabled && <Badge>No two-factor</Badge>}
            {!m.is_active && <Badge tone="warning">Deactivated</Badge>}
            {manage && m.id !== me.id ? <><Select aria-label={`Role for ${m.full_name}`} className="w-48" value={m.role} disabled={update.isPending || !m.is_active} onChange={(e) => update.mutate({ id: m.id, role: e.target.value as RoleCode })} options={options} /><Button size="sm" variant="ghost" className="w-24" onClick={() => (m.is_active ? setTarget(m) : update.mutate({ id: m.id, is_active: true }))}>{m.is_active ? "Deactivate" : "Reactivate"}</Button></> : <Badge>{m.role_name}</Badge>}
          </li>))}</ul></Card>}</Query>{manage && <Invitations roles={options} />}</> },
        { value: "roles", label: "Roles", content: <Query q={roles}>{(rs) => <Card title="What each role can do" description="Roles are built in. Permissions are enforced by the server on every request." flush><ul className="divide-y divide-line border-t border-line">{rs.map((r) => <li key={r.code} className="grid gap-2 px-5 py-4 md:grid-cols-[16rem_1fr] md:gap-6"><div><p className="font-medium">{r.name}</p><p className="mt-0.5 text-meta text-muted">{r.description}</p></div><p className="flex flex-wrap content-start gap-1.5">{PERMISSION_GROUPS(r.permissions).map((p) => <Badge key={p} className="whitespace-normal">{p}</Badge>)}</p></li>)}</ul></Card>}</Query> },
      ]} />
      {adding && <InviteUser roles={options} onClose={() => setAdding(false)} />}
      <ConfirmDialog open={!!target} onOpenChange={(o) => !o && setTarget(null)} title={`Deactivate ${target?.full_name}?`} description="They lose access to this organization right away. Their past work stays in the record, and you can reactivate them later." confirm="Deactivate" danger loading={update.isPending} onConfirm={() => target && update.mutate({ id: target.id, is_active: false })} />
    </>
  );
}
function InviteUser({ roles, onClose }: { roles: { value: string; label: string }[]; onClose: () => void }) {
  const { register, handleSubmit, formState: { errors } } = useForm({ resolver: zodResolver(userSchema), defaultValues: { full_name: "", email: "", role: "soc_analyst" } });
  const invite = useAction((v: z.infer<typeof userSchema>) => api.post<Invitation>("/users/invitations", v), { success: (i) => `${i.email} invited`, onSuccess: onClose });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Invite user" description="They get an email with a link to choose their own password. The link works once, for 3 days.">
      <form noValidate className="space-y-4" onSubmit={handleSubmit((v) => invite.mutate(v))}>
        <Field label="Full name" error={errors.full_name?.message}>{(p) => <Input {...p} autoComplete="off" {...register("full_name")} />}</Field>
        <Field label="Email" error={errors.email?.message}>{(p) => <Input {...p} type="email" autoComplete="off" {...register("email")} />}</Field>
        <Field label="Role">{(p) => <Select {...p} options={roles} {...register("role")} />}</Field>
        <DialogActions><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" loading={invite.isPending}>Send invitation</Button></DialogActions>
      </form>
    </Dialog>
  );
}
function Invitations({ roles }: { roles: { value: string; label: string }[] }) {
  const q = useGet<Invitation[]>("/users/invitations");
  const options = useGet<AuthOptions>("/auth/options");
  const cancel = useAction((email: string) => api.post("/users/invitations/cancel", { email }), { success: "Invitation cancelled" });
  if (!q.data?.length) return null;
  return (
    <Card title="Waiting to join" className="mt-4" flush description={options.data?.mail_to_folder ? "This server has no email set up. The links are saved in backend/data/outbox." : "Someone whose address already has a FraudShield account cannot accept. Invite them at another address."}>
      <ul className="divide-y divide-line border-t border-line">{q.data.map((i) => (
        <li key={i.email} className="flex flex-wrap items-center gap-x-4 gap-y-3 px-5 py-3.5">
          <div className="min-w-44 flex-1"><p className="font-medium">{i.full_name}</p><p className="text-meta break-all text-muted">{i.email}</p></div>
          <p className="text-meta text-muted">Expires {dateOnly(i.expires_at)}</p>
          <Badge>{roles.find((r) => r.value === i.role)?.label ?? label(i.role)}</Badge>
          <Button size="sm" variant="ghost" aria-label={`Cancel invitation for ${i.full_name}`} disabled={cancel.isPending} onClick={() => cancel.mutate(i.email)}>Cancel</Button>
        </li>))}</ul>
    </Card>
  );
}

const ZONES = Intl.supportedValuesOf("timeZone").map((z) => ({ value: z, label: z.replaceAll("_", " ") }));
export function OrganizationPage() {
  const q = useGet<Organization>("/organizations/current");
  return <><PageHeader title="Organization" description="Settings that apply to everyone in this organization." /><Query q={q}>{(o) => <OrgForm key={JSON.stringify(o)} o={o} />}</Query></>;
}
function OrgForm({ o }: { o: Organization }) {
  const { me, setMe, can, switchOrg } = useAuth();
  const manage = can("org:manage");
  const [v, setV] = useState({ name: o.name, timezone: o.timezone, alert_threshold: String(o.settings.alert_threshold), audit_reads: o.settings.audit_reads, require_mfa: o.settings.require_mfa });
  const members = useGet<Member[]>("/users", undefined, { enabled: manage });
  const without = members.data?.filter((m) => m.is_active && !m.mfa_enabled).length;
  const save = useAction(() => api.patch<Organization>("/organizations/current", { ...v, alert_threshold: Number(v.alert_threshold) }), { success: "Settings saved", onSuccess: (n) => setMe({ ...me, organization: n, memberships: me.memberships.map((m) => (m.organization_id === n.id ? { ...m, organization_name: n.name } : m)) }) });
  const dirty = v.name !== o.name || v.timezone !== o.timezone || Number(v.alert_threshold) !== o.settings.alert_threshold || v.audit_reads !== o.settings.audit_reads || v.require_mfa !== o.settings.require_mfa;
  const zones = ZONES.some((z) => z.value === o.timezone) ? ZONES : [{ value: o.timezone, label: o.timezone.replaceAll("_", " ") }, ...ZONES];
  return (
    <div className="grid items-start gap-4 lg:grid-cols-12">
      <Card title="Settings" description={manage ? undefined : "Only organization admins can change these."} className="lg:col-span-8">
        <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined); }}>
          <div className="grid gap-5 sm:grid-cols-2">
            <Field label="Name">{(p) => <Input {...p} required minLength={2} maxLength={200} disabled={!manage} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} />}</Field>
            <Field label="Timezone" hint="Used for every time shown and for quiet-hours detection">{(p) => <Select {...p} disabled={!manage} value={v.timezone} onChange={(e) => setV({ ...v, timezone: e.target.value })} options={zones} />}</Field>
            <Field label="Alert threshold" hint="An event scoring this or higher raises an alert (1 to 100)">{(p) => <Input {...p} type="number" min={1} max={100} step={1} required disabled={!manage} value={v.alert_threshold} onChange={(e) => setV({ ...v, alert_threshold: e.target.value })} />}</Field>
          </div>
          <div className="flex items-start justify-between gap-6 border-t border-line pt-5"><div><p className="font-medium">Log record views</p><p className="mt-0.5 max-w-[60ch] text-meta text-muted">Also write an audit entry each time someone opens a transaction or alert. Changes, downloads and exports are always logged.</p></div><Switch label="Log record views" checked={v.audit_reads} disabled={!manage} onChange={(audit_reads) => setV({ ...v, audit_reads })} /></div>
          <div className="flex items-start justify-between gap-6 border-t border-line pt-5"><div><p className="font-medium">Require two-factor sign-in</p><p className="mt-0.5 max-w-[60ch] text-meta text-muted">Anyone without it must set it up before they can do anything else, including people signed in now. Systems that send events with an API key are not affected, but one that signs in as a user will stop working.</p>
            {manage && !me.mfa_enabled && !v.require_mfa ? <p className="mt-1.5 text-meta">Turn it on for yourself in <TextLink to="/settings">Settings</TextLink> first.</p> : !!without && <p className="mt-1.5 text-meta">{without === 1 ? "1 active person does" : `${without} active people do`} not have it yet.</p>}
          </div><Switch label="Require two-factor sign-in" checked={v.require_mfa} disabled={!manage || (!me.mfa_enabled && !v.require_mfa)} onChange={(require_mfa) => setV({ ...v, require_mfa })} /></div>
          {manage && <div className="flex justify-end"><Button type="submit" variant="primary" disabled={!dirty} loading={save.isPending}>Save changes</Button></div>}
        </form>
      </Card>
      <div className="grid gap-4 lg:col-span-4">
        <Card title="Profile"><Facts columns={1} items={[["Identifier", o.slug], ["Country", o.country], ["Currency", o.default_currency], ["Data", o.is_demo ? "Synthetic demonstration data" : "Live"]]} /></Card>
        <Card title="Your organizations"><ul className="space-y-3">{me.memberships.map((m) => <li key={m.organization_id} className="flex items-center justify-between gap-3"><div className="min-w-0"><p className="truncate font-medium">{m.organization_name}</p><p className="text-meta text-muted">{m.role_name}</p></div>{m.organization_id === o.id ? <Badge tone="accent">Current</Badge> : <SwitchButton onSwitch={() => switchOrg(m.organization_id)} />}</li>)}</ul></Card>
      </div>
      {manage && <><AccountsCard /><ApiKeysCard /></>}
    </div>
  );
}
function SwitchButton({ onSwitch }: { onSwitch: () => Promise<void> }) {
  const go = useAction(onSwitch);
  return <Button size="sm" loading={go.isPending} onClick={() => go.mutate(undefined)}>Switch</Button>;
}

function browser(ua: string | null) {
  if (!ua) return "Unknown browser";
  const find = (l: [RegExp, string][]) => l.find(([r]) => r.test(ua))?.[1];
  const name = find([[/Edg\//, "Edge"], [/OPR\//, "Opera"], [/Firefox\//, "Firefox"], [/Chrome\//, "Chrome"], [/Safari\//, "Safari"]]);
  const os = find([[/Windows/, "Windows"], [/Android/, "Android"], [/iPhone|iPad/, "iOS"], [/Mac OS X/, "macOS"], [/Linux/, "Linux"]]);
  return name ? `${name}${os ? ` on ${os}` : ""}` : ua;
}

const pwSchema = z.object({ current_password: z.string().min(1, "Enter your current password"), new_password: password, confirm: z.string() }).refine((v) => v.new_password === v.confirm, { path: ["confirm"], message: "The passwords do not match" });
export function SettingsPage() {
  const { me, setMe, adopt } = useAuth();
  const { theme, setTheme } = useTheme();
  const [name, setName] = useState(me.full_name);
  const saveName = useAction(() => api.patch<Me>("/auth/me", { full_name: name }), { success: "Name saved", onSuccess: setMe });
  const form = useForm({ resolver: zodResolver(pwSchema), defaultValues: { current_password: "", new_password: "", confirm: "" } });
  const change = useAction((v: z.infer<typeof pwSchema>) => api.post<TokenResponse>("/auth/change-password", { current_password: v.current_password, new_password: v.new_password }), { success: "Password changed. Other sessions were signed out.", onSuccess: (t) => { adopt(t); form.reset(); } });
  const sessions = useGet<Session[]>("/auth/sessions", undefined, { enabled: !me.is_demo_visitor });
  const revoke = useAction((id: string) => api.delete(`/auth/sessions/${id}`), { success: "Session signed out" });
  const health = useGet<Health>("/health/ready", undefined, { refetchInterval: 30_000 });
  const e = form.formState.errors;
  return (
    <>
      <PageHeader title="Settings" description="Your account and this browser." />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        {me.is_demo_visitor
          ? <Card title="Profile" description="A shared demo account, so its name, password and sessions cannot be changed"><Facts items={[["Name", me.full_name], ["Email", me.email], ["Role", me.role_name]]} /></Card>
          : <>
        <Card title="Profile"><form className="space-y-4" onSubmit={(ev) => { ev.preventDefault(); saveName.mutate(undefined); }}><Field label="Full name">{(p) => <Input {...p} required minLength={2} maxLength={200} value={name} onChange={(ev) => setName(ev.target.value)} />}</Field><Facts items={[["Email", me.email], ["Role", me.role_name]]} /><div className="flex justify-end"><Button type="submit" variant="primary" disabled={!name.trim() || name.trim() === me.full_name} loading={saveName.isPending}>Save name</Button></div></form></Card>
        <Card title="Password" description="Changing it signs you out everywhere else"><form noValidate className="space-y-4" onSubmit={form.handleSubmit((v) => change.mutate(v))}><Field label="Current password" error={e.current_password?.message}>{(p) => <Input {...p} type="password" autoComplete="current-password" {...form.register("current_password")} />}</Field><Field label="New password" error={e.new_password?.message} hint="At least 12 characters">{(p) => <Input {...p} type="password" autoComplete="new-password" {...form.register("new_password")} />}</Field><Field label="Repeat new password" error={e.confirm?.message}>{(p) => <Input {...p} type="password" autoComplete="new-password" {...form.register("confirm")} />}</Field><div className="flex justify-end"><Button type="submit" variant="primary" loading={change.isPending}>Change password</Button></div></form></Card>
        <TwoFactorCard />
          </>}
        <Card title="Appearance"><div role="radiogroup" aria-label="Theme" className="grid grid-cols-2 gap-3">{(["dark", "light"] as const).map((t) => <label key={t} className={cx("cursor-pointer rounded-control border p-3 transition-colors focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-accent", theme === t ? "border-accent" : "border-line hover:border-control")}><span data-theme={t} className="mb-3 flex h-16 gap-1.5 overflow-hidden rounded-tag border border-line bg-bg p-1.5" aria-hidden><span className="w-1/4 rounded-[3px] bg-sidebar" /><span className="flex-1 space-y-1.5"><span className="block h-2 w-1/2 rounded-[3px] bg-accent" /><span className="block h-8 rounded-[3px] border border-line bg-surface" /></span></span><span className="flex items-center gap-2"><input type="radio" name="theme" className="size-4 accent-[var(--accent)]" checked={theme === t} onChange={() => setTheme(t)} />{label(t)}</span></label>)}</div></Card>
        <Card title="System health"><Query q={{ ...health, data: health.data }}>{(h) => <ul className="divide-y divide-line">{Object.entries(h.checks).map(([k, c]) => <li key={k} className="flex items-center justify-between py-2.5"><span>{label(k)}</span><span className="flex items-center gap-3"><span className="num text-meta text-muted">{c.latency_ms} ms</span><Badge tone={c.ok ? "success" : "critical"}>{c.ok ? "Working" : "Failing"}</Badge></span></li>)}</ul>}</Query></Card>
        {!me.is_demo_visitor && <Card title="Active sessions" className="lg:col-span-2" flush><Query q={sessions}>{(rows) => <ul className="divide-y divide-line border-t border-line">{rows.map((s) => <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3"><div className="min-w-0"><p className="max-w-[60ch] truncate font-medium">{browser(s.user_agent)}</p><p className="text-meta text-muted">{s.ip_address}, signed in {dateOnly(s.signed_in_at)}, active <Time iso={s.last_active_at} ago /></p></div>{s.current ? <Badge tone="accent">This session</Badge> : <Button size="sm" disabled={revoke.isPending} onClick={() => revoke.mutate(s.id)}><LogOut className="size-3.5" aria-hidden />Sign out</Button>}</li>)}</ul>}</Query></Card>}
      </div>
    </>
  );
}
