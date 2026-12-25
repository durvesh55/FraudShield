"""Role-based access control: built-in roles and their permissions.

This module is the single source of truth. The migration seeds `roles` / `role_permissions`
from it, and tests assert the matrix.
"""

from __future__ import annotations

from enum import StrEnum


class P(StrEnum):
    DASHBOARD_READ = "dashboard:read"
    TRANSACTIONS_READ = "transactions:read"
    AUTH_EVENTS_READ = "auth_events:read"
    EVENTS_INGEST = "events:ingest"
    DETECTION_READ = "detection:read"
    RULES_MANAGE = "rules:manage"
    ML_MANAGE = "ml:manage"
    ALERTS_READ = "alerts:read"
    ALERTS_WRITE = "alerts:write"
    INCIDENTS_READ = "incidents:read"
    INCIDENTS_WRITE = "incidents:write"
    EVIDENCE_READ = "evidence:read"
    EVIDENCE_WRITE = "evidence:write"
    REPORTS_EXPORT = "reports:export"
    AUDIT_READ = "audit:read"
    SIMULATOR_RUN = "simulator:run"
    USERS_READ = "users:read"
    USERS_MANAGE = "users:manage"
    ORG_READ = "org:read"
    ORG_MANAGE = "org:manage"


_READ_CORE = {P.DASHBOARD_READ, P.TRANSACTIONS_READ, P.AUTH_EVENTS_READ, P.DETECTION_READ,
              P.ALERTS_READ, P.INCIDENTS_READ, P.ORG_READ}

ROLE_PERMISSIONS: dict[str, set[P]] = {
    "org_admin": set(P),
    "security_manager": set(P) - {P.USERS_MANAGE, P.ORG_MANAGE},
    "soc_analyst": _READ_CORE | {P.ALERTS_WRITE, P.INCIDENTS_WRITE, P.EVIDENCE_READ, P.EVIDENCE_WRITE,
                                  P.REPORTS_EXPORT, P.SIMULATOR_RUN, P.EVENTS_INGEST, P.USERS_READ},
    "auditor": _READ_CORE | {P.EVIDENCE_READ, P.REPORTS_EXPORT, P.AUDIT_READ, P.USERS_READ},
    "viewer": set(_READ_CORE),
}

ROLE_LABELS = {
    "org_admin": ("Organization Admin", "Full control of the organization, users and configuration."),
    "security_manager": ("Security Manager", "Manages detection, models, alerts and investigations."),
    "soc_analyst": ("SOC Analyst", "Triages alerts, investigates incidents and manages evidence."),
    "auditor": ("Auditor", "Read-only access including audit logs, evidence and report exports."),
    "viewer": ("Viewer", "Read-only access to dashboards, transactions, alerts and incidents."),
}

# A role may only be granted by someone holding at least this role's permissions.
ROLE_RANK = {"viewer": 0, "auditor": 1, "soc_analyst": 1, "security_manager": 2, "org_admin": 3}


def permissions_for(role: str) -> set[str]:
    return {p.value for p in ROLE_PERMISSIONS.get(role, set())}
