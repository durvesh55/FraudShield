import { Copy, Download, ShieldCheck } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { type FormEvent, useState } from "react";
import { useAuth } from "@/app/auth";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";
import type { Me } from "@/lib/types";
import { Dialog, DialogActions, useToast } from "@/ui/overlays";
import { Badge, Button, Card, Field, Input } from "@/ui/primitives";
import { AccessLayout } from "./access-layout";

type Codes = { recovery_codes: string[] };
type Step = "setup" | "disable" | "codes" | null;

function SaveCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const toast = useToast();
  const text = codes.join("\n");
  const save = () => {
    const url = URL.createObjectURL(new Blob([`FraudShield recovery codes. Each works once.\n\n${text}\n`], { type: "text/plain" }));
    Object.assign(document.createElement("a"), { href: url, download: "fraudshield-recovery-codes.txt" }).click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  };
  return (
    <>
      <ul aria-label="Recovery codes" className="grid gap-x-6 gap-y-2 rounded-control bg-elevated p-4 font-mono text-meta sm:grid-cols-2">{codes.map((c) => <li key={c}>{c}</li>)}</ul>
      <div className="mt-4 flex gap-2"><Button size="sm" onClick={save}><Download className="size-3.5" aria-hidden />Download</Button><Button size="sm" onClick={() => { navigator.clipboard.writeText(text).then(() => toast.success("Codes copied"), (e) => toast.error(e)); }}><Copy className="size-3.5" aria-hidden />Copy</Button></div>
      <DialogActions><Button variant="primary" onClick={onDone}>I have saved them</Button></DialogActions>
    </>
  );
}

function Setup({ onCodes, onClose }: { onCodes: (c: string[]) => void; onClose: () => void }) {
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [offer, setOffer] = useState<{ secret: string; uri: string } | null>(null);
  const begin = useAction(() => api.post<{ secret: string; uri: string }>("/auth/mfa/setup", { password }), { onSuccess: setOffer });
  const enable = useAction(() => api.post<Codes>("/auth/mfa/enable", { code }), { success: "Two-factor sign-in is on", onSuccess: (r) => onCodes(r.recovery_codes) });
  const go = (fn: { mutate: (v: undefined) => void }) => (e: FormEvent) => { e.preventDefault(); fn.mutate(undefined); };
  if (!offer) return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Turn on two-factor sign-in" description="You need an authenticator app on your phone, such as Google Authenticator, Microsoft Authenticator or 1Password.">
      <form className="space-y-4" onSubmit={go(begin)}>
        <Field label="Your password">{(p) => <Input {...p} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}</Field>
        <DialogActions><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" loading={begin.isPending} disabled={!password}>Continue</Button></DialogActions>
      </form>
    </Dialog>
  );
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Scan this with your authenticator app" description="Then type the 6-digit code it shows.">
      <div className="flex justify-center"><span className="rounded-control border border-line bg-white p-4"><QRCodeSVG value={offer.uri} size={184} title="Setup code for your authenticator app" /></span></div>
      <p className="mt-4 text-meta text-muted">Cannot scan it? Type this key into the app: <span className="font-mono break-all text-ink select-all" data-testid="mfa-secret">{offer.secret.match(/.{4}/g)!.join(" ")}</span></p>
      <form className="mt-4 space-y-4" onSubmit={go(enable)}>
        <Field label="Code from the app">{(p) => <Input {...p} autoFocus required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,7}" maxLength={7} className="num" value={code} onChange={(e) => setCode(e.target.value)} />}</Field>
        <DialogActions><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary" loading={enable.isPending} disabled={code.replace(/\D/g, "").length !== 6}>Turn on</Button></DialogActions>
      </form>
    </Dialog>
  );
}

function Confirm({ title, description, action, danger, loading, onClose, onSubmit }: { title: string; description: string; action: string; danger?: boolean; loading: boolean; onClose: () => void; onSubmit: (v: { password: string; code: string }) => void }) {
  const [v, setV] = useState({ password: "", code: "" });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={title} description={description}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onSubmit(v); }}>
        <Field label="Your password">{(p) => <Input {...p} type="password" autoComplete="current-password" required value={v.password} onChange={(e) => setV({ ...v, password: e.target.value })} />}</Field>
        <Field label="Authenticator or recovery code">{(p) => <Input {...p} autoComplete="one-time-code" required minLength={6} maxLength={24} value={v.code} onChange={(e) => setV({ ...v, code: e.target.value })} />}</Field>
        <DialogActions><Button onClick={onClose}>Cancel</Button><Button type="submit" variant={danger ? "danger" : "primary"} loading={loading}>{action}</Button></DialogActions>
      </form>
    </Dialog>
  );
}

export function TwoFactorCard() {
  const { me, setMe } = useAuth();
  const [step, setStep] = useState<Step>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const required = me.organization.settings.require_mfa;
  const refresh = () => { void api.get<Me>("/auth/me").then(setMe); };
  const show = (c: string[]) => { setStep(null); setCodes(c); };
  const disable = useAction((v: { password: string; code: string }) => api.post("/auth/mfa/disable", v), { success: "Two-factor sign-in is off", onSuccess: () => { setStep(null); refresh(); } });
  const replace = useAction((v: { password: string; code: string }) => api.post<Codes>("/auth/mfa/recovery-codes", v), { success: "The old recovery codes no longer work", onSuccess: (r) => show(r.recovery_codes) });
  return (
    <Card title="Two-factor sign-in" description="A code from your phone, as well as your password" actions={<Badge tone={me.mfa_enabled ? "success" : "neutral"}>{me.mfa_enabled ? "On" : "Off"}</Badge>}>
      {me.mfa_enabled ? <>
        <p className={me.recovery_codes_left < 3 ? "text-warning-text" : "text-muted"}>{me.recovery_codes_left} of 10 recovery codes left. {me.recovery_codes_left < 3 ? "Create new ones before you run out." : "Use one if you lose your phone."}</p>
        <div className="mt-4 flex flex-wrap justify-end gap-2">{required ? <p className="mr-auto self-center text-meta text-muted">Required by {me.organization.name}</p> : <Button onClick={() => setStep("disable")}>Turn off</Button>}<Button onClick={() => setStep("codes")}>New recovery codes</Button></div>
      </> : <>
        <p className="text-muted">Someone who learns your password still cannot sign in without your phone.</p>
        <div className="mt-4 flex justify-end"><Button variant="primary" onClick={() => setStep("setup")}><ShieldCheck className="size-4" aria-hidden />Turn on</Button></div>
      </>}
      {step === "setup" && <Setup onClose={() => setStep(null)} onCodes={show} />}
      {step === "disable" && <Confirm title="Turn off two-factor sign-in?" description="Your password alone will be enough to sign in." action="Turn off" danger loading={disable.isPending} onClose={() => setStep(null)} onSubmit={disable.mutate} />}
      {step === "codes" && <Confirm title="Create new recovery codes" description="The codes you have now stop working." action="Create codes" loading={replace.isPending} onClose={() => setStep(null)} onSubmit={replace.mutate} />}
      {codes && <Dialog open onOpenChange={(o) => { if (!o) { setCodes(null); refresh(); } }} title="Save your recovery codes" description="They let you in if you lose your phone. This is the only time they are shown."><SaveCodes codes={codes} onDone={() => { setCodes(null); refresh(); }} /></Dialog>}
    </Card>
  );
}

/** Replaces the whole app until the person has set it up; the server refuses everything else meanwhile. */
export function TwoFactorRequired() {
  const { me, logout, switchOrg } = useAuth();
  const leave = useAction(logout);
  const go = useAction(switchOrg);
  return (
    <AccessLayout title="Set up two-factor sign-in" intro={<>{me.organization.name} requires it for everyone. It takes about a minute, and then you can carry on.</>}>
      <div className="mt-6"><TwoFactorCard /></div>
      <div className="mt-6 flex flex-wrap gap-2">
        {me.memberships.filter((m) => m.organization_id !== me.organization.id).map((m) => <Button key={m.organization_id} disabled={go.isPending} onClick={() => go.mutate(m.organization_id)}>Switch to {m.organization_name}</Button>)}
        <Button variant="ghost" loading={leave.isPending} onClick={() => leave.mutate(undefined)}>Sign out</Button>
      </div>
    </AccessLayout>
  );
}
