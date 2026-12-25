const LOCALE = "en-IN";

export function money(value: string | number, currency = "INR", digits = 2): string {
  return new Intl.NumberFormat(LOCALE, { style: "currency", currency, minimumFractionDigits: digits, maximumFractionDigits: digits }).format(Number(value));
}
/** ₹1.24 Cr, ₹8 L, ₹45K: how Indian finance teams read large amounts. */
export function moneyShort(value: number, currency = "INR"): string {
  if (currency !== "INR") return new Intl.NumberFormat("en", { style: "currency", currency, notation: "compact" }).format(value);
  const units: [number, string][] = [[1e7, " Cr"], [1e5, " L"], [1e3, "K"]];
  const unit = units.find(([n]) => Math.abs(value) >= n);
  return unit ? `₹${(value / unit[0]).toLocaleString(LOCALE, { maximumFractionDigits: 2 })}${unit[1]}` : `₹${Math.round(value)}`;
}
export const count = (n: number) => n.toLocaleString(LOCALE);
export const percent = (n: number | null | undefined, digits = 0) => (n == null ? "–" : `${(n * 100).toFixed(digits)}%`);

let zone: string | undefined;
/** Every timestamp is shown in the organization's timezone, matching how rules evaluate hours. */
export const setTimezone = (tz: string) => { zone = tz; };

const fmt = (iso: string, o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", { timeZone: zone, ...o }).format(new Date(iso));
export const dateTime = (iso: string) => fmt(iso, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
export const dateTimeFull = (iso: string) => fmt(iso, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
export const dateOnly = (iso: string) => fmt(iso, { day: "2-digit", month: "short", year: "numeric" });
export const timeOnly = (iso: string) => fmt(iso, { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** Buckets arrive as wall-clock times in the organization's timezone, without an offset. */
export function bucketLabel(bucket: string, unit: "hour" | "day"): string {
  const d = new Date(`${bucket.slice(0, 19)}Z`);
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...(unit === "hour" ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short" }) }).format(d);
}

export function relative(iso: string, now = Date.now()): string {
  const s = Math.round((now - new Date(iso).getTime()) / 1000);
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  if (s < 86400 * 14) return `${Math.round(s / 86400)} d ago`;
  return dateOnly(iso);
}
export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  return n < 1024 ** 2 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 ** 2).toFixed(1)} MB`;
}
/** snake_case codes to sentence case, keeping initialisms. */
export function label(code: string): string {
  const s = code.replace(/[_.]/g, " ").replace(/\botp\b/gi, "OTP").replace(/\bupi\b/gi, "UPI").replace(/\batm\b/gi, "ATM").replace(/\bapi\b/gi, "API");
  return s.charAt(0).toUpperCase() + s.slice(1);
}
export function initials(name: string): string {
  const p = name.trim().split(/\s+/);
  return ((p[0]?.[0] ?? "") + (p.length > 1 ? p.at(-1)![0] : "")).toUpperCase();
}
/** Change against the previous period; null when there is nothing to compare with. */
export const change = (now: number, before: number): number | null => (before === 0 ? null : (now - before) / before);
