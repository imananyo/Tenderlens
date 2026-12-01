/** Indian number formatting helpers. Pure functions — covered by Vitest. */

export function groupIN(n: number): string {
  return new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(Math.round(n));
}

export function inr(value: number | null | undefined, opts: { compact?: boolean; fallback?: string } = {}): string {
  const { compact = true, fallback = "Refer docs" } = opts;
  if (value === null || value === undefined || Number.isNaN(value)) return fallback;
  const v = Number(value);
  if (!compact) return `₹${groupIN(v)}`;
  const abs = Math.abs(v);
  if (abs >= 1e7) return `₹${trim(v / 1e7)} Cr`;
  if (abs >= 1e5) return `₹${trim(v / 1e5)} L`;
  return `₹${groupIN(v)}`;
}

export function money(value: number | null | undefined, currency = "INR"): string {
  if (currency === "INR") return inr(value);
  if (value === null || value === undefined) return "Not stated";
  return new Intl.NumberFormat("en-US", { style: "currency", currency, maximumFractionDigits: 0 }).format(value);
}

function trim(n: number): string {
  const s = n >= 100 ? n.toFixed(0) : n >= 10 ? n.toFixed(1) : n.toFixed(2);
  return s.replace(/\.0+$/, "").replace(/(\.\d*[1-9])0+$/, "$1");
}

export function count(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return groupIN(n);
}

export function pct(n: number | null | undefined, digits = 1): string {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(digits)}%`;
}

export function date(iso: string | null | undefined, withTime = false): string {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-IN", {
    day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata",
    ...(withTime ? { hour: "2-digit", minute: "2-digit" } : {}),
  });
}

export function daysLeft(iso: string | null | undefined, now: Date = new Date()): number | null {
  if (!iso) return null;
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  return Math.ceil((d.getTime() - now.getTime()) / 86400000);
}

export function closingLabel(iso: string | null | undefined, now: Date = new Date()): { text: string; tone: "danger" | "warn" | "ok" | "muted" } {
  const d = daysLeft(iso, now);
  if (d === null) return { text: "No deadline", tone: "muted" };
  if (d < 0) return { text: `Closed ${date(iso)}`, tone: "muted" };
  if (d === 0) return { text: "Closes today", tone: "danger" };
  if (d <= 3) return { text: `${d} day${d === 1 ? "" : "s"} left`, tone: "danger" };
  if (d <= 7) return { text: `${d} days left`, tone: "warn" };
  return { text: `Closes ${date(iso)}`, tone: "ok" };
}

export const STATUS_LABEL: Record<string, string> = {
  active: "Active", closed: "Closed", under_evaluation: "Under evaluation", awarded: "Awarded", cancelled: "Cancelled",
};

export function monthLabel(ym: string): string {
  const [y, m] = ym.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleString("en-IN", { month: "short", year: "2-digit", timeZone: "UTC" });
}
