import { useQueryClient } from "@tanstack/react-query";
import { Command } from "cmdk";
import { Bell, Check, ChevronRight, ChevronsUpDown, House, LogOut, Menu as MenuIcon, Moon, PanelLeftClose, PanelLeftOpen, Search, Settings, Sun, X } from "lucide-react";
import { Dialog as RDialog, Popover } from "radix-ui";
import { Suspense, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useAuth } from "@/app/auth";
import { useTheme } from "@/app/theme";
import { api } from "@/lib/api";
import { initials, relative } from "@/lib/format";
import { useGet } from "@/lib/hooks";
import type { Notifications, SearchResult } from "@/lib/types";
import { Menu, MenuItem, MenuLabel, MenuSeparator, useToast } from "@/ui/overlays";
import { Avatar, Button, CardSkeleton, cx, IconButton, SeverityBadge, Tip } from "@/ui/primitives";
import { ITEMS, NAV } from "./nav";

export function Logo({ compact }: { compact?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="size-8 shrink-0" aria-hidden>
        <path d="M16 3.5 27 8v8.200c0 6.500-4.500 11-11 13-6.500-2-11-6.500-11-13V8z" fill="color-mix(in srgb, var(--accent) 14%, transparent)" stroke="var(--accent)" strokeWidth="2" strokeLinejoin="round" />
        <path d="M11 18.500v-3M16 18.500v-8M21 18.500v-5" stroke="var(--accent)" strokeWidth="2.400" strokeLinecap="round" />
      </svg>
      {!compact && <span className="font-display text-[1.125rem] font-extrabold tracking-tight">FraudShield</span>}
    </span>
  );
}

function NavList({ compact, onNavigate }: { compact?: boolean; onNavigate?: () => void }) {
  const { can } = useAuth();
  return (
    <nav aria-label="Main" className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
      {NAV.map((g) => {
        const items = g.items.filter((i) => !i.permission || can(i.permission));
        if (!items.length) return null;
        return (
          <div key={g.group} role="group" aria-label={g.group}>
            {compact ? <div className="mx-2 mb-2 h-px bg-line first:hidden" /> : <p className="mb-1.5 px-3 text-caption text-muted">{g.group}</p>}
            <ul className="space-y-0.5">
              {items.map(({ to, label, icon: Icon }) => {
                const link = (
                  <NavLink to={to} onClick={onNavigate} aria-label={compact ? label : undefined}
                    className={({ isActive }) => cx("relative flex h-10 items-center gap-3 rounded-control border px-3 transition-colors", compact && "justify-center",
                      isActive ? "border-accent/25 bg-linear-to-r from-accent/18 to-indigo/8 font-medium text-ink shadow-[inset_0_1px_0_var(--edge)] [&_svg]:text-accent-text" : "border-transparent text-muted hover:bg-elevated hover:text-ink")}>
                    <Icon className="size-[1.125rem] shrink-0" aria-hidden />{!compact && label}
                  </NavLink>
                );
                return <li key={to}>{compact ? <Tip content={label} side="right">{link}</Tip> : link}</li>;
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function OrgSwitcher() {
  const { me, switchOrg } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  return (
    <Menu align="start" className="min-w-72" trigger={
      <button type="button" aria-label={`Organization: ${me.organization.name}`} className="flex h-10 max-w-[15rem] min-w-0 items-center gap-2 rounded-control border border-line bg-surface px-3 font-medium transition hover:border-control">
        <span className="truncate">{me.organization.name}</span><ChevronsUpDown className="size-3.5 shrink-0 text-muted" aria-hidden />
      </button>}>
      <MenuLabel>Your organizations</MenuLabel>
      {me.memberships.map((m) => {
        const current = m.organization_id === me.organization.id;
        return (
          <MenuItem key={m.organization_id} onSelect={() => {
            if (current) return;
            // Detail pages belong to the old organization, so land somewhere that exists in both.
            switchOrg(m.organization_id).then(() => { void navigate("/dashboard"); toast.success(`Switched to ${m.organization_name}`); }, (e) => toast.error(e));
          }}>
            <span className="min-w-0 flex-1"><span className="block truncate font-medium">{m.organization_name}</span><span className="block text-caption text-muted">{m.role_name}</span></span>
            {current && <Check className="size-4 text-accent-text" aria-label="Current" />}
          </MenuItem>
        );
      })}
    </Menu>
  );
}

function NotificationCenter() {
  const q = useGet<Notifications>("/notifications", undefined, { refetchInterval: 20_000 });
  const client = useQueryClient();
  const unread = q.data?.unread ?? 0;
  const [open, setOpen] = useState(false);
  const markSeen = () => { if (unread) void api.post("/notifications/seen").then(() => client.invalidateQueries({ queryKey: ["/notifications"] }), () => {}); };
  return (
    // Items stay highlighted while the panel is open and are marked read when it closes.
    <Popover.Root open={open} onOpenChange={(o) => { setOpen(o); if (!o) markSeen(); }}>
      <Popover.Trigger asChild>
        <Button variant="ghost" size="icon" className="relative" aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}>
          <Bell className="size-[1.125rem]" aria-hidden />
          {unread > 0 && <span className="num absolute top-0.5 right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger-fill px-1 text-[0.625rem] font-semibold text-white" aria-hidden>{unread}</span>}
        </Button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content align="end" sideOffset={8} collisionPadding={8} aria-label="Notifications" className="glass z-50 w-[min(24rem,calc(100vw-1rem))] animate-pop rounded-card outline-none">
          <p className="border-b border-[var(--glass-line)] px-4 py-3 font-semibold">Notifications</p>
          <ul className="max-h-[60dvh] overflow-y-auto p-1.5">
            {q.data?.items.map((n) => (
              <li key={n.id}><Link to={n.link} onClick={() => { setOpen(false); markSeen(); }} className="flex gap-3 rounded-tag px-2.5 py-2.5 hover:bg-ink/8">
                <span className={cx("mt-1.5 size-2 shrink-0 rounded-full", n.unread ? "bg-accent" : "bg-transparent")} aria-hidden />
                <span className="min-w-0 flex-1"><span className="block font-medium">{n.title}{n.unread && <span className="sr-only"> (unread)</span>}</span><span className="block text-meta text-muted">{n.body}</span>
                  <span className="mt-1.5 flex items-center gap-2"><SeverityBadge level={n.severity} /><span className="text-caption text-muted">{relative(n.at)}</span></span></span>
              </Link></li>
            ))}
            {q.data?.items.length === 0 && <li className="px-4 py-8 text-center text-muted">No open high-severity alerts, and nothing assigned to you.</li>}
            {!!q.error && !q.data && <li className="px-4 py-8 text-center text-muted">Notifications could not be loaded.</li>}
          </ul>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

const RESULT_PATH: Record<SearchResult["type"], (id: string) => string> = {
  alert: (id) => `/alerts/${id}`, incident: (id) => `/incidents/${id}`, transaction: (id) => `/transactions/${id}`, account: (id) => `/transactions?account=${id}`,
};
const GROUPS: [SearchResult["type"], string][] = [["alert", "Alerts"], ["incident", "Investigations"], ["transaction", "Transactions"], ["account", "Accounts"]];

function CommandPalette({ open, setOpen }: { open: boolean; setOpen: (o: boolean) => void }) {
  const { can } = useAuth();
  const navigate = useNavigate();
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  useEffect(() => { const t = setTimeout(() => setTerm(text.trim()), 200); return () => clearTimeout(t); }, [text]);
  const q = useGet<SearchResult[]>("/search", { q: term }, { enabled: open && term.length >= 2 });
  const go = (to: string) => { setOpen(false); setText(""); void navigate(to); };
  const pages = ITEMS.filter((i) => (!i.permission || can(i.permission)) && i.label.toLowerCase().includes(text.trim().toLowerCase()));
  const results = term.length >= 2 ? q.data ?? [] : [];
  const item = "flex cursor-pointer items-center gap-3 rounded-tag px-3 py-2 data-[selected=true]:bg-ink/8";
  const group = "[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-caption [&_[cmdk-group-heading]]:text-muted";
  return (
    <RDialog.Root open={open} onOpenChange={setOpen}>
      <RDialog.Portal>
        <RDialog.Overlay className="fixed inset-0 z-40 bg-[var(--scrim)]" />
        <RDialog.Content aria-describedby={undefined} className="glass fixed top-[12dvh] left-1/2 z-50 w-[min(38rem,calc(100vw-2rem))] -translate-x-1/2 animate-pop overflow-hidden rounded-card">
          <RDialog.Title className="sr-only">Search</RDialog.Title>
          <Command shouldFilter={false} loop label="Search FraudShield">
            <div className="flex items-center gap-3 border-b border-[var(--glass-line)] px-4">
              <Search className="size-4 text-muted" aria-hidden />
              <Command.Input value={text} onValueChange={setText} maxLength={100} placeholder="Search customers, alerts, incidents, transactions or pages" className="h-12 flex-1 bg-transparent outline-none placeholder:text-muted" />
            </div>
            <Command.List className="max-h-[55dvh] overflow-y-auto p-1.5">
              {!pages.length && !results.length && <p className="px-4 py-8 text-center text-muted" role="status">{q.isFetching || term !== text.trim() ? "Searching…" : q.error ? "Search failed. Try again." : `No results for “${text}”`}</p>}
              {GROUPS.map(([type, heading]) => {
                const rows = results.filter((r) => r.type === type);
                return rows.length > 0 && (
                  <Command.Group key={type} heading={heading} className={group}>
                    {rows.map((r) => <Command.Item key={r.id} value={`${type}-${r.id}`} onSelect={() => go(RESULT_PATH[type](r.id))} className={item}><span className="min-w-0"><span className="block truncate font-medium">{r.title}</span><span className="block truncate text-caption text-muted">{r.subtitle}</span></span></Command.Item>)}
                  </Command.Group>
                );
              })}
              {pages.length > 0 && <Command.Group heading="Pages" className={group}>{pages.map(({ to, label, icon: Icon }) => <Command.Item key={to} value={`page-${to}`} onSelect={() => go(to)} className={item}><Icon className="size-4 text-muted" aria-hidden />{label}</Command.Item>)}</Command.Group>}
            </Command.List>
          </Command>
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

function UserMenu() {
  const { me, logout } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  return (
    <Menu trigger={<button type="button" aria-label={`${initials(me.full_name)} account menu for ${me.full_name}`} className="rounded-full"><Avatar name={me.full_name} size="md" /></button>}>
      <div className="px-2.5 py-2"><p className="font-medium">{me.full_name}</p><p className="text-caption text-muted">{me.email}</p><p className="mt-1 text-caption text-muted">{me.role_name}</p></div>
      <MenuSeparator />
      <MenuItem onSelect={() => void navigate("/")}><House className="size-4" aria-hidden />Home page</MenuItem>
      <MenuItem onSelect={() => void navigate("/settings")}><Settings className="size-4" aria-hidden />Settings</MenuItem>
      <MenuItem onSelect={() => { logout().catch((e) => toast.error(e, "Could not sign out")); }}><LogOut className="size-4" aria-hidden />Sign out</MenuItem>
    </Menu>
  );
}

function Breadcrumbs() {
  const [root, id] = useLocation().pathname.split("/").filter(Boolean);
  const item = ITEMS.find((i) => i.to === `/${root}`);
  if (!item || !id) return null;
  const leaf = { transactions: "Transaction", alerts: "Alert", incidents: "Investigation" }[root!] ?? "Details";
  return (
    <nav aria-label="Breadcrumb" className="mb-3 text-meta text-muted">
      <ol className="flex items-center gap-1.5"><li><Link className="hover:text-ink" to={item.to}>{item.label}</Link></li><li aria-hidden><ChevronRight className="size-3.5" /></li><li aria-current="page" className="text-ink">{leaf}</li></ol>
    </nav>
  );
}

export function AppShell() {
  const { theme, setTheme } = useTheme();
  const [compact, setCompact] = useState(() => localStorage.getItem("fs-sidebar") === "compact");
  const [drawer, setDrawer] = useState(false);
  const [palette, setPalette] = useState(false);
  const { pathname } = useLocation();

  useEffect(() => { localStorage.setItem("fs-sidebar", compact ? "compact" : "full"); }, [compact]);
  useEffect(() => { window.scrollTo(0, 0); document.title = `${ITEMS.find((i) => pathname.startsWith(i.to))?.label ?? "FraudShield"} · FraudShield`; }, [pathname]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((o) => !o); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="ambient flex min-h-dvh bg-fixed!">
      <a href="#main" className="sr-only z-50 rounded-control bg-accent px-4 py-2 font-medium text-accent-ink focus:not-sr-only focus:fixed focus:top-3 focus:left-3">Skip to content</a>
      <aside className={cx("sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-sidebar transition-[width] duration-200 lg:flex", compact ? "w-[4.5rem]" : "w-60")}>
        <div className={cx("flex h-16 items-center", compact ? "justify-center" : "px-5")}><Link to="/dashboard" aria-label="FraudShield home"><Logo compact={compact} /></Link></div>
        <NavList compact={compact} />
        <div className={cx("border-t border-line p-3", compact && "flex justify-center")}>
          <Button variant="ghost" size={compact ? "icon" : "md"} className={cx(!compact && "w-full justify-start px-3")} aria-label={compact ? "Expand sidebar" : undefined} onClick={() => setCompact(!compact)}>
            {compact ? <PanelLeftOpen className="size-[1.125rem]" aria-hidden /> : <><PanelLeftClose className="size-[1.125rem]" aria-hidden />Collapse</>}
          </Button>
        </div>
      </aside>

      <RDialog.Root open={drawer} onOpenChange={setDrawer}>
        <RDialog.Portal>
          <RDialog.Overlay className="fixed inset-0 z-40 bg-[var(--scrim)] lg:hidden" />
          <RDialog.Content aria-describedby={undefined} className="fixed inset-y-0 left-0 z-50 flex w-72 max-w-[85vw] animate-slide flex-col border-r border-line bg-sidebar lg:hidden">
            <RDialog.Title className="sr-only">Navigation</RDialog.Title>
            <div className="flex h-16 items-center justify-between px-5"><Logo /><RDialog.Close asChild><Button variant="ghost" size="icon" aria-label="Close navigation"><X className="size-4" /></Button></RDialog.Close></div>
            <NavList onNavigate={() => setDrawer(false)} />
          </RDialog.Content>
        </RDialog.Portal>
      </RDialog.Root>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-2 border-b border-line bg-[var(--bar)] px-4 backdrop-blur-xl sm:gap-3 lg:px-8">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation" onClick={() => setDrawer(true)}><MenuIcon className="size-5" /></Button>
          <OrgSwitcher />
          <div className="flex-1" />
          <button type="button" onClick={() => setPalette(true)} aria-keyshortcuts="Control+K" className="flex h-10 items-center gap-2.5 rounded-control border-line px-2.5 text-muted transition hover:text-ink md:w-64 md:border md:bg-surface md:px-3 md:hover:border-control">
            <Search className="size-4" aria-hidden /><span className="sr-only md:not-sr-only md:flex-1 md:text-left">Search</span>{" "}<kbd className="hidden rounded-tag border border-line px-1.5 font-sans text-caption md:block">Ctrl K</kbd>
          </button>
          <IconButton label={theme === "dark" ? "Use light theme" : "Use dark theme"} onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>{theme === "dark" ? <Sun className="size-[1.125rem]" aria-hidden /> : <Moon className="size-[1.125rem]" aria-hidden />}</IconButton>
          <NotificationCenter />
          <UserMenu />
        </header>
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[100rem] flex-1 px-4 py-6 outline-none lg:px-8">
          <Breadcrumbs />
          <Suspense fallback={<CardSkeleton lines={8} />}><Outlet /></Suspense>
        </main>
      </div>
      <CommandPalette open={palette} setOpen={setPalette} />
    </div>
  );
}
