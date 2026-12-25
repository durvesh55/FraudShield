import type { Level } from "@/lib/types";

/** One account takeover from the seeded demo data, with the scores the detection engine gave it. */
export type Part = [name: string, points: number];
export interface Moment { time: string; minute: number; title: string; text: string; level: Level | null; parts: Part[] }

const DEVICE: Part = ["Unusual IP/device", 15], TIMING: Part = ["Unusual timing", 10];
export const TAKEOVER: Moment[] = [
  { time: "02:10", minute: 0, title: "Three failed logins", text: "Someone tries a password from a device and network this customer has never used, in the middle of the night.", level: "LOW", parts: [DEVICE, TIMING] },
  { time: "02:11", minute: 1, title: "A fourth failure", text: "Repeated failures become a signal of their own. FraudShield raises an alert here, eight minutes before any money moves.", level: "MEDIUM", parts: [DEVICE, ["Authentication anomaly", 11], TIMING] },
  { time: "02:14", minute: 4, title: "Password reset, then a sign-in", text: "The attacker is in. Alone, each step looks ordinary, so the score drops back. The history is kept.", level: "LOW", parts: [DEVICE, TIMING] },
  { time: "02:17", minute: 7, title: "A new payee is added", text: "Adding a payee is not scored by itself. It is remembered and counted against whatever comes next.", level: null, parts: [] },
  { time: "02:20", minute: 10, title: "₹6,94,517 leaves the account", text: "Now everything lines up. The transfer joins the same alert, which becomes critical with every reason attached.", level: "CRITICAL", parts: [["Unusual amount", 20], DEVICE, ["New beneficiary", 15], ["Authentication anomaly", 15], TIMING, ["Behavioural deviation", 10]] },
];
export const total = (m: Moment) => m.parts.reduce((n, [, p]) => n + p, 0);
