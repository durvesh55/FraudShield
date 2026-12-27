"""Seeded synthetic scenarios. Pure functions: same inputs, same events. Nothing here is real.

Customer networks use private 10.0.0.0/8 addresses and intruders use 100.64.0.0/10, so no
generated IP can belong to a real internet host.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

Kind = Literal["transaction", "auth_event", "beneficiary"]
UA_KNOWN = "FraudShieldSim/1.0 (Android 15; Mobile)"
UA_INTRUDER = "FraudShieldSim/1.0 (Windows NT 10.0; Desktop)"
PAYEES = [("Asha Traders", "HDFC Bank", "HDFC0001234"), ("Nilgiri Foods", "State Bank of India", "SBIN0004321"),
          ("Kaveri Electricals", "ICICI Bank", "ICIC0002211"), ("Sahyadri Books", "Axis Bank", "UTIB0000456"),
          ("Meera Rentals", "Kotak Mahindra Bank", "KKBK0000789"), ("Deccan Motors", "Canara Bank", "CNRB0001122")]
MULES = ["R K Enterprises", "Skyline Services", "Global Link Trading", "Prime Digital Solutions",
         "Zenith Exports"]
CITIES = ["Pune", "Mumbai", "Bengaluru", "Hyderabad", "Chennai", "Ahmedabad", "Kochi", "Jaipur"]


@dataclass(slots=True)
class SimEvent:
    offset: float  # seconds from the scenario's start on the simulated clock
    kind: Kind
    data: dict[str, Any]
    label: Literal["fraud", "normal"] = "normal"
    creates: str | None = None  # name under which a new beneficiary can be referenced
    beneficiary: str | None = None  # reference to a beneficiary, or "known" for an existing one
    customer: int = 0  # which of the scenario's accounts this happens on


@dataclass(slots=True)
class Persona:
    """Stable habits for one simulated customer, derived from the account reference."""

    typical_amount: float
    device_id: str
    ip_prefix: str
    city: str
    start_hour: int
    end_hour: int

    @classmethod
    def of(cls, account_ref: str) -> Persona:
        r = random.Random(f"persona:{account_ref}")
        return cls(typical_amount=r.choice([1800, 3200, 4500, 7000, 11000]), city=r.choice(CITIES),
                   device_id=f"dev-{hashlib.sha256(account_ref.encode()).hexdigest()[:12]}",
                   ip_prefix=f"10.{r.randint(1, 254)}.{r.randint(0, 254)}", start_hour=r.choice([8, 9]),
                   end_hour=r.choice([19, 20, 21]))


@dataclass(slots=True)
class Build:
    rng: random.Random
    persona: Persona
    amount: float
    salt: str
    events: list[SimEvent] = field(default_factory=list)

    def _access(self, intruder: bool) -> dict[str, Any]:
        if intruder:
            h = hashlib.sha256(f"intruder:{self.salt}".encode()).digest()
            return {"device_id": f"dev-{h.hex()[:12]}", "ip_address": f"100.{64 + h[0] % 64}.{h[1]}.{h[2] or 1}",
                    "location_city": "Unknown"}
        return {"device_id": self.persona.device_id, "location_city": self.persona.city,
                "ip_address": f"{self.persona.ip_prefix}.{self.rng.randint(2, 250)}"}

    def auth(self, at: float, event_type: str, outcome: str, intruder: bool = False) -> None:
        self.events.append(SimEvent(at, "auth_event", {
            "event_type": event_type, "outcome": outcome,
            "user_agent": UA_INTRUDER if intruder else UA_KNOWN, **self._access(intruder)},
            "fraud" if intruder else "normal"))

    def add_payee(self, at: float, key: str, fraud: bool) -> None:
        name, bank, ifsc = self.rng.choice(PAYEES)
        self.events.append(SimEvent(at, "beneficiary", {
            "name": self.rng.choice(MULES) if fraud else name, "bank_name": bank, "ifsc": ifsc,
            "account_number_last4": f"{self.rng.randint(0, 9999):04d}"},
            "fraud" if fraud else "normal", creates=key))

    def pay(self, at: float, amount: float, *, to: str = "known", fraud: bool = False, intruder: bool = False,
            channel: str | None = None, note: str = "Payment") -> None:
        self.events.append(SimEvent(at, "transaction", {
            "amount": f"{max(amount, 1):.2f}", "channel": channel or self.rng.choice(["mobile", "upi", "web"]),
            "txn_type": "transfer" if to != "known" else self.rng.choice(["payment", "transfer"]),
            "description": note, **self._access(intruder)}, "fraud" if fraud else "normal", beneficiary=to))

    def usual_amount(self) -> float:
        return round(min(self.rng.lognormvariate(0, 0.55), 4) * self.persona.typical_amount, 2)


def _normal(b: Build) -> None:
    b.auth(0, "login", "success")
    b.auth(20, "otp_verification", "success")
    at = 120.0
    for _ in range(4):
        b.pay(at, b.usual_amount(), note=b.rng.choice(["Groceries", "Utility bill", "Rent share", "Fuel", "Books"]))
        at += b.rng.uniform(1500, 2700)


def _new_payee(b: Build) -> None:
    b.auth(0, "login", "success")
    b.auth(25, "otp_verification", "success")
    b.add_payee(120, "mule", True)
    b.pay(420, b.amount, to="mule", fraud=True, channel="web", note="Property advance")


def _takeover(b: Build) -> None:
    for i in range(4):
        b.auth(i * 35, "login", "failure", True)
    b.auth(200, "password_reset", "success", True)
    b.auth(260, "login", "success", True)
    b.auth(290, "otp_verification", "failure", True)
    b.auth(330, "otp_verification", "success", True)
    b.add_payee(420, "mule", True)
    b.pay(600, b.amount, to="mule", fraud=True, intruder=True, channel="web", note="Urgent transfer")


def _failed_auth(b: Build) -> None:
    for i in range(8):
        b.auth(i * b.rng.uniform(25, 40), "login", "failure", True)
    b.auth(400, "otp_verification", "failure", True)


def _burst(b: Build) -> None:
    b.auth(0, "login", "success")
    b.add_payee(40, "mule", True)
    for i in range(8):
        b.pay(90 + i * b.rng.uniform(30, 45), b.amount / 8 * b.rng.uniform(0.85, 1.15), to="mule", fraud=True,
              channel="upi", note="Split transfer")


def _new_device(b: Build) -> None:
    b.auth(0, "login", "success", True)
    b.auth(30, "device_change", "success", True)
    b.pay(240, b.amount, fraud=True, intruder=True, channel="mobile", note="Transfer from new device")


def _anomaly_transfer(b: Build) -> None:
    for i in range(3):
        b.auth(i * 40, "otp_verification", "failure", True)
    b.auth(180, "login", "success", True)
    b.pay(420, b.amount, fraud=True, intruder=True, channel="web", note="Transfer after failed OTP")


def _behaviour(b: Build) -> None:
    b.auth(0, "login", "success")
    for i in range(4):
        b.add_payee(60 + i * 50, f"mule{i}", True)
    for i in range(4):
        b.pay(400 + i * 200, b.amount / 4 * b.rng.uniform(0.9, 1.1), to=f"mule{i}", fraud=True, channel="web",
              note="Vendor settlement")


def _mule_ring(b: Build) -> None:
    """One person drives several customers' accounts from one device, staying under every limit."""
    payee = {"name": b.rng.choice(MULES), "bank_name": "Canara Bank", "ifsc": "CNRB0001122",
             "account_number_last4": f"{b.rng.randint(0, 9999):04d}"}
    for n in range(RING_SIZE):
        first, at = len(b.events), n * 1500.0
        b.auth(at, "login", "success", True)
        b.auth(at + 30, "otp_verification", "success", True)
        b.events.append(SimEvent(at + 90, "beneficiary", dict(payee), "fraud", creates=f"ring{n}"))
        b.pay(at + 420, b.amount / RING_SIZE * b.rng.uniform(0.9, 1.04), to=f"ring{n}", fraud=True, intruder=True,
              channel="upi", note="Service charges")
        for e in b.events[first:]:
            e.customer = n


RING_SIZE = 4


@dataclass(frozen=True, slots=True)
class Scenario:
    code: str
    name: str
    description: str
    expected: str
    start_hour: int
    default_amount: float
    uses_amount: bool
    is_attack: bool
    build: Callable[[Build], None]
    accounts: int = 1  # synthetic customers involved, starting with the chosen one


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("normal_activity", "Normal banking activity",
             "A customer signs in from a known device and makes everyday payments.",
             "Low scores and no alert.", 11, 4000, False, False, _normal),
    Scenario("new_beneficiary_high_value", "New beneficiary, high-value transfer",
             "A new payee is added and receives a large transfer minutes later.",
             "FS-001 and FS-003 fire.", 15, 800_000, True, True, _new_payee),
    Scenario("account_takeover", "Account takeover",
             "Failed logins, a password reset, a new device, then a large night-time transfer to a new payee.",
             "Several independent factors combine into a CRITICAL score.", 2, 800_000, True, True, _takeover),
    Scenario("repeated_failed_auth", "Repeated failed authentication",
             "A run of failed logins and OTP checks from an unknown device.",
             "FS-004 fires.", 3, 0, False, True, _failed_auth),
    Scenario("transaction_burst", "Transaction burst",
             "One amount is split into eight quick transfers.", "FS-002 fires.", 14, 240_000, True, True, _burst),
    Scenario("unusual_device", "Unusual IP and device",
             "A sign-in and transfer from a device and network never seen on the account.",
             "FS-005 and FS-001 fire. The score is usually MEDIUM, below the default alert threshold of 60.", 22, 250_000, True, True, _new_device),
    Scenario("auth_anomaly_transfer", "Authentication anomaly, then transfer",
             "Failed OTP checks are followed by a sign-in and a transfer.", "FS-009 fires.", 23, 300_000, True,
             True, _anomaly_transfer),
    Scenario("unusual_behaviour", "Unusual behavioural activity",
             "Four payees are added in minutes, then all are paid far above the usual rate.",
             "FS-007 and FS-008 fire.", 4, 600_000, True, True, _behaviour),
    Scenario("mule_ring", "Mule ring",
             "One device signs in to four customers' accounts and sends a modest amount from each to the same payee.",
             "No alert: every transfer stays below the limits. Fraud Network links the four customers.",
             13, 180_000, True, True, _mule_ring, RING_SIZE),
)
BY_CODE = {s.code: s for s in SCENARIOS}


def generate(code: str, account_ref: str, seed: int, amount: float | None, salt: str) -> list[SimEvent]:
    s = BY_CODE[code]
    b = Build(random.Random(f"{code}:{account_ref}:{seed}"), Persona.of(account_ref),
              amount if amount and s.uses_amount else s.default_amount, salt)
    s.build(b)
    return sorted(b.events, key=lambda e: e.offset)
