import { AlertTriangle, ChevronDown, Inbox, Loader2, RotateCw } from "lucide-react";
import { Label as RLabel, Slot, Switch as RSwitch, Tooltip as RTooltip } from "radix-ui";
import { type ComponentProps, type PointerEvent, type ReactNode, useId } from "react";
import { Link } from "react-router";
import { ApiError } from "@/lib/api";
import { initials, label as text } from "@/lib/format";
import type { AlertStatus, IncidentStatus, Level, Priority } from "@/lib/types";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

const VARIANTS = {
  primary: "bg-linear-to-b from-[var(--button-top)] to-accent text-accent-ink shadow-[0_1px_2px_rgb(15_23_42/0.2)] hover:brightness-110 active:translate-y-px",
  onBand: "bg-white text-deep hover:bg-on-band active:translate-y-px", // on the cobalt band, the same in both themes
  deep: "bg-deep text-white hover:bg-cobalt active:translate-y-px", // on lemon, the same in both themes
  secondary: "border border-line bg-elevated text-ink shadow-[inset_0_1px_0_var(--edge)] hover:border-control active:translate-y-px",
  ghost: "text-muted hover:bg-elevated hover:text-ink",
  danger: "bg-danger-fill text-white hover:brightness-110",
};
interface ButtonProps extends ComponentProps<"button"> { variant?: keyof typeof VARIANTS; size?: "sm" | "md" | "icon"; loading?: boolean; asChild?: boolean }

export function Button({ variant = "secondary", size = "md", loading, asChild, className, children, disabled, type = "button", ...p }: ButtonProps) {
  const cls = cx(
    "inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-control font-medium transition duration-150 disabled:opacity-55",
    size === "sm" ? "h-8 px-3 text-meta" : size === "icon" ? "size-10" : "h-10 px-4", VARIANTS[variant], className);
  if (asChild) return <Slot.Root className={cls} {...p}>{children}</Slot.Root>;
  return (
    <button type={type} className={cls} disabled={disabled || loading} aria-busy={loading || undefined} {...p}>
      {loading && <Loader2 className="size-4 animate-spin" aria-hidden />}{children}
    </button>
  );
}

export function Tip({ content, children, side = "top" }: { content: ReactNode; children: ReactNode; side?: "top" | "right" | "bottom" | "left" }) {
  return (
    <RTooltip.Root>
      <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
      <RTooltip.Portal>
        <RTooltip.Content side={side} sideOffset={6} className="glass z-50 max-w-72 animate-pop rounded-tag px-2.5 py-1.5 text-caption text-ink">{content}</RTooltip.Content>
      </RTooltip.Portal>
    </RTooltip.Root>
  );
}

export function IconButton({ label, ...p }: ButtonProps & { label: string }) {
  return <Tip content={label}><Button variant="ghost" size="icon" aria-label={label} {...p} /></Tip>;
}

export function Card({ title, description, actions, children, className, flush }: {
  title?: ReactNode; description?: ReactNode; actions?: ReactNode; children?: ReactNode; className?: string; flush?: boolean;
}) {
  return (
    <section className={cx("panel flex min-w-0 flex-col", flush && "overflow-hidden", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-5 pt-4 pb-3">
          <div className="min-w-0">
            <h2 className="text-section font-bold">{title}</h2>
            {description && <p className="mt-0.5 text-meta text-muted">{description}</p>}
          </div>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cx("min-w-0 flex-1", !flush && "px-5 pb-5", !flush && !title && !actions && "pt-5")}>{children}</div>
    </section>
  );
}

/** Leans a surface a few degrees towards a mouse pointer. Touch and reduced-motion users get a flat card. */
export function Tilt({ className, ...p }: ComponentProps<"div">) {
  const move = (e: PointerEvent<HTMLDivElement>) => {
    if (e.pointerType !== "mouse" || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const el = e.currentTarget, box = el.getBoundingClientRect();
    const x = (e.clientX - box.left) / box.width, y = (e.clientY - box.top) / box.height;
    for (const [k, v] of [["--rx", `${(0.5 - y) * 9}deg`], ["--ry", `${(x - 0.5) * 9}deg`], ["--gx", `${x * 100}%`], ["--gy", `${y * 100}%`]] as const) el.style.setProperty(k, v);
  };
  const reset = (e: PointerEvent<HTMLDivElement>) => { e.currentTarget.style.setProperty("--rx", "0deg"); e.currentTarget.style.setProperty("--ry", "0deg"); };
  return <div className={cx("panel tilt relative", className)} onPointerMove={move} onPointerLeave={reset} {...p} />;
}

export function PageHeader({ title, description, actions, meta }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; meta?: ReactNode }) {
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {meta && <div className="mb-2 flex flex-wrap items-center gap-2">{meta}</div>}
        <h1 className="text-title font-extrabold tracking-tight">{title}</h1>
        {description && <p className="mt-1 max-w-[70ch] text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/* ---- Forms ---- */
export function Field({ label, error, hint, children, className }: {
  label: string; error?: string; hint?: ReactNode; className?: string;
  children: (a: { id: string; "aria-invalid"?: boolean; "aria-describedby"?: string }) => ReactNode;
}) {
  const id = useId();
  const note = error ?? hint;
  return (
    <div className={className}>
      <RLabel.Root htmlFor={id} className="mb-1.5 block text-meta font-medium">{label}</RLabel.Root>
      {children({ id, "aria-invalid": error ? true : undefined, "aria-describedby": note ? `${id}-note` : undefined })}
      {note && <p id={`${id}-note`} role={error ? "alert" : undefined} className={cx("mt-1.5 text-caption", error ? "text-critical-text" : "text-muted")}>{note}</p>}
    </div>
  );
}
export const Input = ({ className, ...p }: ComponentProps<"input">) => <input className={cx("field", className)} {...p} />;
export const Textarea = ({ className, ...p }: ComponentProps<"textarea">) => <textarea className={cx("field h-auto min-h-24 py-2", className)} {...p} />;
export function Select({ options, className, placeholder, ...p }: ComponentProps<"select"> & { options: { value: string; label: string }[]; placeholder?: string }) {
  return (
    <span className={cx("relative block", className)}>
      <select className="field appearance-none truncate pr-8" {...p}>
        {placeholder !== undefined && <option value="">{placeholder}</option>}
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
      <ChevronDown className="pointer-events-none absolute top-1/2 right-2.5 size-4 -translate-y-1/2 text-muted" aria-hidden />
    </span>
  );
}
export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <RSwitch.Root checked={checked} onCheckedChange={onChange} disabled={disabled} aria-label={label}
      className="relative h-5 w-9 shrink-0 rounded-full border border-control bg-elevated transition data-[state=checked]:border-accent data-[state=checked]:bg-accent disabled:opacity-50">
      <RSwitch.Thumb className="block size-3.5 translate-x-0.5 rounded-full bg-muted transition-transform data-[state=checked]:translate-x-4 data-[state=checked]:bg-accent-ink" />
    </RSwitch.Root>
  );
}

/* ---- Status vocabulary ---- */
const TONES = {
  neutral: "border-line bg-elevated text-muted",
  accent: "border-accent/35 bg-accent/10 text-accent-text",
  indigo: "border-indigo/40 bg-indigo/10 text-indigo",
  critical: "border-critical/40 bg-critical/10 text-critical-text",
  high: "border-high/40 bg-high/10 text-high-text",
  warning: "border-warning/40 bg-warning/10 text-warning-text",
  success: "border-success/35 bg-success/10 text-success-text",
};
export type Tone = keyof typeof TONES;
export const Badge = ({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) => (
  <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap rounded-tag border px-2 py-0.5 text-caption font-medium", TONES[tone], className)}>{children}</span>
);

export const LEVEL_TONE: Record<Level, Tone> = { LOW: "success", MEDIUM: "warning", HIGH: "high", CRITICAL: "critical" };
export const LEVEL_VAR: Record<Level, string> = { LOW: "var(--success)", MEDIUM: "var(--warning)", HIGH: "var(--high)", CRITICAL: "var(--critical)" };
const RANK: Record<Level, number> = { LOW: 1, MEDIUM: 2, HIGH: 3, CRITICAL: 4 };

/** Severity is shown by bar count and word as well as colour, so it survives colour blindness and print. */
export function SeverityBadge({ level }: { level: Level }) {
  return (
    <Badge tone={LEVEL_TONE[level]}>
      <svg viewBox="0 0 14 10" className="h-2.5 w-3.5" aria-hidden>
        {[1, 2, 3, 4].map((n) => <rect key={n} x={(n - 1) * 3.7} y={10 - n * 2.5} width="2.6" height={n * 2.5} rx="0.6" fill="currentColor" opacity={n <= RANK[level] ? 1 : 0.25} />)}
      </svg>
      {text(level.toLowerCase())}
    </Badge>
  );
}
export function Score({ value, level }: { value: number | null; level: Level | null }) {
  if (value === null || !level) return <span className="text-muted">–</span>;
  return (
    <span className="num inline-flex items-center gap-2 font-medium">
      <span className="h-1.5 w-10 overflow-hidden rounded-full bg-elevated" aria-hidden><span className="block h-full rounded-full" style={{ width: `${value}%`, background: LEVEL_VAR[level] }} /></span>
      {value}
    </span>
  );
}
const STATUS_TONE: Record<string, Tone> = {
  new: "accent", triaged: "indigo", in_progress: "indigo", escalated: "high", resolved: "success", open: "accent", investigating: "indigo",
  contained: "warning", closed: "neutral", completed: "neutral", pending: "warning", failed: "critical", reversed: "neutral", running: "accent",
  stopped: "warning", verified: "success", mismatch: "critical", missing: "critical", unverified: "warning", success: "success", failure: "critical",
};
export const StatusPill = ({ status }: { status: AlertStatus | IncidentStatus | string }) => <Badge tone={STATUS_TONE[status] ?? "neutral"}>{text(status)}</Badge>;
export const PriorityBadge = ({ priority }: { priority: Priority }) => <SeverityBadge level={priority.toUpperCase() as Level} />;
export const SimulatedTag = () => <Badge className="border-dashed">Simulated</Badge>;

export function Avatar({ name, size = "sm" }: { name: string; size?: "sm" | "md" }) {
  return <span aria-hidden className={cx("inline-flex shrink-0 items-center justify-center rounded-full bg-indigo/20 font-semibold text-ink", size === "sm" ? "size-6 text-[0.625rem]" : "size-8 text-caption")}>{initials(name)}</span>;
}
export const Person = ({ user }: { user: { full_name: string } | null }) => user
  ? <span className="inline-flex min-w-0 items-center gap-2"><Avatar name={user.full_name} /><span className="truncate">{user.full_name}</span></span>
  : <span className="text-muted">Unassigned</span>;
export const Mono = ({ children, className }: { children: ReactNode; className?: string }) => <span className={cx("font-mono text-caption break-all", className)}>{children}</span>;
export const TextLink = ({ className, ...p }: ComponentProps<typeof Link>) => <Link className={cx("font-medium text-accent-text underline-offset-4 hover:underline", className)} {...p} />;

export function Facts({ items, columns = 2 }: { items: [string, ReactNode][]; columns?: 1 | 2 | 3 }) {
  return (
    <dl className={cx("grid gap-x-6 gap-y-4", columns === 1 ? "" : columns === 2 ? "grid-cols-2" : "sm:grid-cols-2 xl:grid-cols-3")}>
      {items.map(([k, v]) => <div key={k} className="min-w-0"><dt className="text-caption text-muted">{k}</dt><dd className="mt-0.5 break-words">{v ?? <span className="text-muted">Not recorded</span>}</dd></div>)}
    </dl>
  );
}

/* ---- Loading, empty and error states ---- */
export const Skeleton = ({ className }: { className?: string }) => <div aria-hidden className={cx("animate-pulse rounded-tag bg-elevated", className)} />;
export const CardSkeleton = ({ className, lines = 4 }: { className?: string; lines?: number }) => (
  <div className={cx("panel space-y-3 p-5", className)} role="status" aria-label="Loading">
    <Skeleton className="h-4 w-32" />{Array.from({ length: lines }, (_, i) => <Skeleton key={i} className="h-3.5" />)}
  </div>
);
export function EmptyState({ title, children, action, icon: Icon = Inbox }: { title: string; children?: ReactNode; action?: ReactNode; icon?: typeof Inbox }) {
  return (
    <div className="flex flex-col items-center px-6 py-10 text-center">
      <span className="mb-4 flex size-12 items-center justify-center rounded-card border border-line bg-elevated text-accent-text shadow-[inset_0_1px_0_var(--edge)]"><Icon className="size-5" aria-hidden /></span>
      <p className="font-medium">{title}</p>
      {children && <p className="mt-1 max-w-[52ch] text-muted">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const e = error instanceof ApiError ? error : null;
  return (
    <div role="alert" className="flex flex-col items-center px-6 py-10 text-center">
      <AlertTriangle className="mb-3 size-6 text-critical-text" aria-hidden />
      <p className="font-medium">{e?.status === 404 ? "This record does not exist or is not in your organization" : "This could not be loaded"}</p>
      <p className="mt-1 max-w-[52ch] text-muted">{e?.status === 404 ? "Check the link, or go back to the list." : e?.message ?? "Something unexpected happened."}</p>
      {e?.requestId && <p className="mt-2 text-muted">Request ID <Mono>{e.requestId}</Mono></p>}
      {onRetry && e?.status !== 404 && <Button className="mt-4" onClick={onRetry}><RotateCw className="size-4" aria-hidden />Try again</Button>}
    </div>
  );
}
/** One place that decides between skeleton, error and content. */
export function Query<T>({ q, children, skeleton }: {
  q: { data: T | undefined; error: unknown; refetch: () => unknown }; children: (d: T) => ReactNode; skeleton?: ReactNode;
}) {
  if (q.data !== undefined) return <>{children(q.data)}</>;
  if (q.error) return <div className="panel"><ErrorState error={q.error} onRetry={() => void q.refetch()} /></div>;
  return <>{skeleton ?? <CardSkeleton />}</>;
}
