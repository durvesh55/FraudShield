export type Level = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export const LEVELS: Level[] = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];
export type AlertStatus = "new" | "triaged" | "in_progress" | "escalated" | "resolved";
export type IncidentStatus = "open" | "investigating" | "contained" | "resolved" | "closed";
export type Priority = "critical" | "high" | "medium" | "low";
export type RoleCode = "org_admin" | "security_manager" | "soc_analyst" | "auditor" | "viewer";

export interface PageOf<T> { items: T[]; total: number; page: number; page_size: number }
export interface UserRef { id: string; full_name: string; email: string }
export interface Organization {
  id: string; name: string; slug: string; country: string; timezone: string; default_currency: string; is_demo: boolean;
  settings: { alert_threshold: number; audit_reads: boolean; require_mfa: boolean };
}
export interface Membership { organization_id: string; organization_name: string; role: RoleCode; role_name: string }
export interface Me {
  id: string; email: string; full_name: string; last_login_at: string | null; role: RoleCode; role_name: string;
  permissions: string[]; organization: Organization; memberships: Membership[]; mfa_enabled: boolean; recovery_codes_left: number;
  /** A shared sign-in, so the account itself cannot be changed. */
  is_demo_visitor: boolean;
}
export interface TokenResponse { access_token: string; expires_in: number; user: Me }
export interface Session {
  id: string; ip_address: string | null; user_agent: string | null; signed_in_at: string; last_active_at: string; current: boolean;
}
export interface Member {
  id: string; email: string; full_name: string; role: RoleCode; role_name: string; is_active: boolean; mfa_enabled: boolean;
  last_login_at: string | null; joined_at: string;
}
export interface ApiKey { id: string; name: string; last4: string; created_at: string; expires_at: string | null; last_used_at: string | null; last_used_ip: string | null }
export interface Invitation { email: string; full_name: string; role: RoleCode; expires_at: string }
export interface Role { code: RoleCode; name: string; description: string; permissions: string[] }

export interface Factor { factor: string; label: string; weight: number; contribution: number }
export interface RuleHit {
  rule_code: string; rule_name: string; factor: string; strength: number; contribution: number; explanation: string;
}
export interface Assessment {
  id: string; subject_type: string; subject_id: string; score: number; level: Level; factors: Factor[]; hits: RuleHit[];
  model_score: number | null; engine_version: string; created_at: string;
}
export interface Account {
  id: string; account_ref: string; account_number_masked: string; holder_name: string; account_type: string; branch_city: string;
  status: string; opened_at: string; is_simulated: boolean;
  baseline: { avg_amount?: number; p95_amount?: number; daily_value?: number; active_start?: number; active_end?: number; sample_size?: number };
}
export interface Beneficiary {
  id: string; name: string; bank_name: string; ifsc: string; account_number_masked: string; added_at: string; is_simulated: boolean;
}
export interface Transaction {
  id: string; external_event_id: string; account_id: string; account_ref: string; holder_name: string; beneficiary_name: string | null;
  amount: string; currency: string; channel: string; txn_type: string; status: string; occurred_at: string; is_simulated: boolean;
  risk_score: number | null; risk_level: Level | null;
}
export interface AuthEvent {
  id: string; external_event_id: string; account_id: string; account_ref: string; holder_name: string; event_type: string;
  outcome: "success" | "failure"; ip_address: string | null; device_id: string | null; user_agent: string | null;
  location_city: string | null; occurred_at: string; is_simulated: boolean; risk_score: number | null; risk_level: Level | null;
}
export interface AlertBrief { id: string; reference: string; title: string; severity: Level; risk_score: number; status: AlertStatus; created_at: string }
export interface TransactionDetail extends Transaction {
  ip_address: string | null; device_id: string | null; location_city: string | null; description: string | null; scenario: string | null;
  account: Account; beneficiary: Beneficiary | null; assessment: Assessment | null; alerts: AlertBrief[]; recent_auth_events: AuthEvent[];
}
export interface AccountHistory { account: Account; transactions: Transaction[]; auth_events: AuthEvent[]; beneficiaries: Beneficiary[] }
export interface Alert extends AlertBrief {
  account_id: string; holder_name: string; account_ref: string; triggered_rules: string[]; assignee: UserRef | null; event_count: number;
  first_seen_at: string; last_seen_at: string; resolution: string | null; is_simulated: boolean;
}
export interface IncidentBrief { id: string; reference: string; title: string; priority: Priority; status: IncidentStatus; created_at: string }
export interface LinkedEvent {
  subject_type: string; occurred_at: string; transaction: Transaction | null; auth_event: AuthEvent | null; assessment: Assessment | null;
}
export interface AlertDetail extends Alert {
  resolution_note: string | null; resolved_at: string | null; events: LinkedEvent[]; incidents: IncidentBrief[]; top_assessment: Assessment | null;
}
export interface Note { id: string; body: string; author: UserRef | null; created_at: string }
export interface Evidence {
  id: string; incident_id: string; incident_reference: string; original_filename: string; mime_type: string; size_bytes: number;
  sha256: string; description: string; uploader: UserRef | null; verification_status: "verified" | "mismatch" | "missing" | "unverified";
  last_verified_at: string | null; created_at: string;
}
export interface Incident extends IncidentBrief {
  assignee: UserRef | null; creator: UserRef | null; alert_count: number; evidence_count: number; updated_at: string; resolution: string | null;
}
export interface IncidentDetail extends Incident {
  description: string; resolution_summary: string | null; resolved_at: string | null; alerts: Alert[]; notes: Note[]; evidence: Evidence[];
}
export interface TimelineEntry {
  at: string; kind: "transaction" | "auth_event" | "action"; title: string; detail: string | null; actor: string | null; link: string | null;
}
export interface AuditRow {
  id: string; seq: number; action: string; actor_id: string | null; actor_email: string | null; target_type: string | null;
  target_id: string | null; ip_address: string | null; user_agent: string | null; details: Record<string, unknown>; hash: string; created_at: string;
}
export interface Rule {
  code: string; name: string; description: string; factor: string; factor_label: string; applies_to: string; enabled: boolean;
  alert_always: boolean; version: number; updated_at: string;
  thresholds: { key: string; label: string; unit: string; value: number; default: number; minimum: number; maximum: number }[];
}
export interface Weight { factor: string; label: string; weight: number; default: number }
export interface Confusion {
  tp: number; fp: number; fn: number; tn: number; precision: number | null; recall: number | null; f1: number | null;
  false_positive_rate: number | null;
}
export interface ModelMetrics extends Partial<Confusion> {
  available: boolean; reason?: string; note: string; holdout_rows: number; holdout_fraud: number; holdout_normal: number;
  false_positives?: { transaction_id: string; score: number }[];
}
export interface ModelVersion {
  id: string; algorithm: "isolation_forest" | "logistic_regression"; version: number; training_rows: number; metrics: ModelMetrics;
  artifact_sha256: string; is_active: boolean; created_at: string; feature_names: string[]; params: Record<string, unknown>;
}
export interface Prediction {
  id: string; transaction_id: string; holder_name: string; amount: string; currency: string; score: number; is_anomaly: boolean;
  rule_score: number; rule_level: Level; created_at: string;
}
export interface TopRule { code: string; name: string; hits: number; avg_contribution: number }
interface Kpis { transactions: number; value: number; suspicious: number; critical_alerts: number }
export interface Range { from: string; to: string; bucket: "hour" | "day"; timezone: string }
export type RulesPerformance = Confusion & { labelled: number; note: string };
export interface AnalystOutcomes { resolved: number; by_resolution: Record<string, number>; confirmed_rate: number | null }
export interface Dashboard {
  range: Range; kpis: Kpis; previous: Kpis; open_incidents: number; open_alerts: number;
  risk_distribution: { level: Level; count: number }[];
  activity_by_hour: ({ weekday: number; hour: number } & Record<Level, number>)[];
  trend: { bucket: string; transactions: number; value: number; flagged: number }[];
  top_rules: TopRule[];
  recent_events: {
    kind: "transaction" | "auth_event"; id: string; what: string; outcome: string; holder_name: string; occurred_at: string;
    is_simulated: boolean; risk_score: number; risk_level: Level;
  }[];
  recent_activity: { id: string; actor: string | null; action: string; target_type: string | null; target_id: string | null; reference: string | null; created_at: string }[];
  performance: { rules: RulesPerformance; analyst: AnalystOutcomes; model: { algorithm: string; version: number; metrics: ModelMetrics } | null };
}
export interface DetectionAnalytics {
  range: Range; top_rules: TopRule[]; alert_trend: ({ bucket: string } & Record<Level, number>)[];
  score_histogram: { range: string; count: number }[]; rules_performance: RulesPerformance; analyst: AnalystOutcomes;
  rule_false_positives: { code: string; name: string; on_normal: number; total: number; share: number | null }[];
  scenarios: { scenario: string; transactions: number; max_score: number; avg_score: number }[]; note: string;
}
export interface AuthStats {
  range: Range;
  totals: { login_success: number; login_failure: number; otp_success: number; otp_failure: number; password_resets: number; device_changes: number; unrecognised_access: number };
  trend: { bucket: string; success: number; failure: number; otp_failure: number }[];
  hourly_logins: { hour: number; count: number }[];
}
export interface SuspiciousSession {
  account_id: string; holder_name: string; account_ref: string; device_id: string | null; ip_address: string | null; location_city: string | null;
  events: number; failures: number; signed_in: boolean; max_score: number; first_seen: string; last_seen: string; is_simulated: boolean;
}
export interface Scenario { code: string; name: string; description: string; expected: string; default_amount: number; uses_amount: boolean; is_attack: boolean }
export interface SimRun {
  id: string; scenario: string; seed: number; status: "pending" | "running" | "completed" | "stopped" | "failed"; events_total: number;
  events_generated: number; alerts_generated: number; created_at: string; finished_at: string | null; error: string | null;
  params: { account_id: string; account_ref: string; holder_name: string; amount: number | null; events_per_minute: number };
}
export interface SimEvent {
  id: string; kind: "transaction" | "auth_event" | "beneficiary"; external_event_id: string; title: string; occurred_at: string; label: string;
  risk_score: number | null; risk_level: Level | null; rules: string[]; alert_id: string | null; amount?: string; currency?: string; outcome?: string;
}
export interface SearchResult { type: "alert" | "incident" | "transaction" | "account"; id: string; title: string; subtitle: string }
export interface Notifications {
  unread: number;
  items: { id: string; type: "alert" | "incident"; link: string; severity: Level; title: string; body: string; at: string; unread: boolean }[];
}
export interface Health { status: string; checks: Record<string, { ok: boolean; latency_ms: number }> }

export interface NetworkGroup {
  id: string; first_seen: string; last_seen: string; transfers: number; value: number; transfers_alerted: number; highest_score: number | null;
  currency: string; is_simulated: boolean;
  customers: { id: string; account_ref: string; holder_name: string; branch_city: string; open_alerts: { id: string; reference: string; severity: Level; incident_id: string | null }[] }[];
  shared: { id: string; kind: "device" | "ip" | "payee"; label: string; detail: string | null; customers: number; events: number; failures: number; amount: number }[];
  links: { account_id: string; shared_id: string; events: number; amount: number }[];
  recent_transfers: { id: string; account_id: string; amount: string; currency: string; occurred_at: string; risk_score: number | null; risk_level: Level | null; alerted: boolean }[];
}
export interface FraudNetwork { total_groups: number; ignored_hubs: number; hub_limit: number; groups: NetworkGroup[] }

export interface BacktestSide { alerts: number; alerts_per_day: number; flagged_events: number; levels: Record<Level, number>; performance: Confusion }
export interface Backtest {
  range: { from: string; to: string }; events: number; transactions: number; labelled: number; note: string; current: BacktestSide; proposed: BacktestSide;
  newly_flagged: number; no_longer_flagged: number; matches_recorded: number | null;
  changes: { transaction_id: string; holder_name: string; amount: string; currency: string; occurred_at: string; score_before: number; score_after: number; level_after: Level; now_flagged: boolean; known_outcome: "fraud" | "normal" | null }[];
}
