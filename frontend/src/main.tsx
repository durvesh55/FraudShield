import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Tooltip } from "radix-ui";
import { type ComponentType, lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, isRouteErrorResponse, Link, Navigate, Outlet, RouterProvider, useLocation, useRouteError } from "react-router";
import { AuthProvider, useAuth } from "@/app/auth";
import { ThemeProvider } from "@/app/theme";
import Login from "@/features/login";
import { AppShell, Logo } from "@/layout/AppShell";
import { ApiError } from "@/lib/api";
import { ToastProvider } from "@/ui/overlays";
import { Button, Card, EmptyState, ErrorState } from "@/ui/primitives";
import "./styles.css";

const client = new QueryClient({
  defaultOptions: { queries: { staleTime: 10_000, refetchOnWindowFocus: true, retry: (n, e) => !(e instanceof ApiError && e.status >= 400 && e.status < 500) && n < 2 } },
});

function Root() {
  return <AuthProvider><Outlet /></AuthProvider>;
}
const Splash = () => <div className="flex min-h-dvh items-center justify-center" role="status" aria-label="Loading FraudShield"><div className="animate-pulse"><Logo /></div></div>;

function Protected() {
  const { state, retry } = useAuth();
  const { pathname, search } = useLocation();
  if (state.status === "loading") return <Splash />;
  if (state.status === "error") return <div className="mx-auto max-w-lg pt-[20dvh]"><ErrorState error={state.error} onRetry={retry} /></div>;
  if (state.status === "out") return <Navigate to="/login" replace state={{ from: pathname + search }} />;
  if (state.me.organization.settings.require_mfa && !state.me.mfa_enabled) return <Suspense fallback={<Splash />}><TwoFactorRequired /></Suspense>;
  // Remount per organization so no component keeps state from another tenant.
  return <AppShell key={state.me.organization.id} />;
}
function LoginRoute() {
  const { state } = useAuth();
  const from = (useLocation().state as { from?: string } | null)?.from;
  if (state.status === "loading") return <Splash />;
  return state.status === "in" ? <Navigate to={from?.startsWith("/") && !from.startsWith("//") ? from : "/dashboard"} replace /> : <Login />;
}
function Guard({ permission, page: Page }: { permission?: string; page: ComponentType }) {
  const { can, me } = useAuth();
  if (permission && !can(permission)) return <Card><EmptyState title="You do not have access to this page">Your role is {me.role_name}. Ask an organization admin if you need more access.</EmptyState></Card>;
  return <Page />;
}
const NotFound = () => <Card><EmptyState title="This page does not exist" action={<Button asChild><Link to="/dashboard">Go to Command Center</Link></Button>}>Check the address, or start from the menu.</EmptyState></Card>;
function Crash() {
  const e = useRouteError();
  if (!isRouteErrorResponse(e)) console.error(e);
  return <div className="mx-auto max-w-lg pt-[20dvh]"><EmptyState title="This page stopped working" action={<Button variant="primary" onClick={() => window.location.reload()}>Reload</Button>}>Your work on the server is safe. Reload to continue.</EmptyState></div>;
}

const page = (load: () => Promise<{ default: ComponentType }>, permission?: string) => <Guard permission={permission} page={lazyOnce(load)} />;
const lazyOnce = (load: () => Promise<{ default: ComponentType }>) => lazy(load);
const alerts = () => import("@/features/alerts"), incidents = () => import("@/features/incidents"), txns = () => import("@/features/transactions"), admin = () => import("@/features/admin");

const access = (name: "ForgotPassword" | "ResetPassword" | "Register" | "ConfirmRegistration" | "AcceptInvitation") => { const Page = lazy(() => import("@/features/access").then((m) => ({ default: m[name] }))); return <Suspense fallback={<Splash />}><Page /></Suspense>; };
const Home = lazy(() => import("@/features/home"));

const TwoFactorRequired = lazy(() => import("@/features/two-factor").then((m) => ({ default: m.TwoFactorRequired })));

const router = createBrowserRouter([{
  element: <Root />, errorElement: <Crash />, children: [
    { path: "/", element: <Suspense fallback={<Splash />}><Home /></Suspense> },
    { path: "/login", element: <LoginRoute /> },
    { path: "/forgot-password", element: access("ForgotPassword") },
    { path: "/reset-password", element: access("ResetPassword") },
    { path: "/register", element: access("Register") },
    { path: "/register/confirm", element: access("ConfirmRegistration") },
    { path: "/invitation", element: access("AcceptInvitation") },
    { element: <Protected />, children: [
      { errorElement: <Crash />, children: [
        { path: "/dashboard", element: page(() => import("@/features/dashboard"), "dashboard:read") },
        { path: "/transactions", element: page(() => txns().then((m) => ({ default: m.Transactions })), "transactions:read") },
        { path: "/transactions/:id", element: page(() => txns().then((m) => ({ default: m.TransactionPage })), "transactions:read") },
        { path: "/authentication", element: page(() => import("@/features/authentication"), "auth_events:read") },
        { path: "/detection", element: page(() => import("@/features/detection"), "detection:read") },
        { path: "/network", element: page(() => import("@/features/network"), "detection:read") },
        { path: "/alerts", element: page(() => alerts().then((m) => ({ default: m.Alerts })), "alerts:read") },
        { path: "/alerts/:id", element: page(() => alerts().then((m) => ({ default: m.AlertPage })), "alerts:read") },
        { path: "/incidents", element: page(() => incidents().then((m) => ({ default: m.Incidents })), "incidents:read") },
        { path: "/incidents/:id", element: page(() => incidents().then((m) => ({ default: m.IncidentPage })), "incidents:read") },
        { path: "/evidence", element: page(() => import("@/features/evidence"), "evidence:read") },
        { path: "/audit-logs", element: page(() => import("@/features/audit"), "audit:read") },
        { path: "/reports", element: page(() => import("@/features/reports"), "reports:export") },
        { path: "/analytics", element: page(() => import("@/features/analytics"), "detection:read") },
        { path: "/simulator", element: page(() => import("@/features/simulator"), "simulator:run") },
        { path: "/users", element: page(() => admin().then((m) => ({ default: m.Users })), "users:read") },
        { path: "/organizations", element: page(() => admin().then((m) => ({ default: m.OrganizationPage })), "org:read") },
        { path: "/settings", element: page(() => admin().then((m) => ({ default: m.SettingsPage }))) },
        { path: "*", element: <NotFound /> },
      ] },
    ] },
  ],
}]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider><QueryClientProvider client={client}><Tooltip.Provider delayDuration={300}><ToastProvider><RouterProvider router={router} /></ToastProvider></Tooltip.Provider></QueryClientProvider></ThemeProvider>
  </StrictMode>,
);
