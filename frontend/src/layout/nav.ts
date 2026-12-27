import { Activity, BellRing, Building2, FileCheck2, FileText, FlaskConical, KeyRound, LayoutDashboard, type LucideIcon, ScrollText, SearchCheck, Settings, ShieldAlert, TrendingUp, Users, Waypoints } from "lucide-react";

export interface NavItem { to: string; label: string; icon: LucideIcon; permission?: string }
export const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Workspace", items: [
    { to: "/dashboard", label: "Command Center", icon: LayoutDashboard, permission: "dashboard:read" },
    { to: "/transactions", label: "Transactions", icon: Activity, permission: "transactions:read" },
    { to: "/authentication", label: "Authentication", icon: KeyRound, permission: "auth_events:read" },
    { to: "/detection", label: "Fraud Detection", icon: ShieldAlert, permission: "detection:read" },
    { to: "/network", label: "Fraud Network", icon: Waypoints, permission: "detection:read" },
  ] },
  { group: "Security operations", items: [
    { to: "/alerts", label: "Alerts", icon: BellRing, permission: "alerts:read" },
    { to: "/incidents", label: "Investigations", icon: SearchCheck, permission: "incidents:read" },
    { to: "/evidence", label: "Evidence", icon: FileCheck2, permission: "evidence:read" },
    { to: "/audit-logs", label: "Audit Logs", icon: ScrollText, permission: "audit:read" },
  ] },
  { group: "Analytics", items: [
    { to: "/reports", label: "Reports", icon: FileText, permission: "reports:export" },
    { to: "/analytics", label: "Detection Analytics", icon: TrendingUp, permission: "detection:read" },
  ] },
  { group: "Management", items: [
    { to: "/simulator", label: "Simulator", icon: FlaskConical, permission: "simulator:run" },
    { to: "/users", label: "Users & Roles", icon: Users, permission: "users:read" },
    { to: "/organizations", label: "Organization", icon: Building2, permission: "org:read" },
    { to: "/settings", label: "Settings", icon: Settings },
  ] },
];
export const ITEMS = NAV.flatMap((g) => g.items);
