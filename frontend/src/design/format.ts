import type { ReactNode } from "react";

/** Copy rules §7: latency `12.4 ms`; relative times with absolute tooltip. */
export function formatMs(ms: number | undefined): string {
  return ms === undefined ? "n/a" : `${ms.toFixed(1)} ms`;
}

export function relativeTime(unixSeconds: number, now: number = Date.now()): string {
  const s = Math.max(0, Math.round(now / 1000 - unixSeconds));
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

export function absoluteTime(unixSeconds: number): string {
  return new Date(unixSeconds * 1000).toLocaleString();
}

/** Safe JSON parse: returns the raw string when it is not JSON. */
export function safeParse(raw: string): unknown {
  try {
    return JSON.parse(raw) as unknown;
  } catch {
    return raw;
  }
}

/** Turns a parsed JSON value into KeyValue items (objects → keys; other → single "value"). */
export function toKeyValueItems(v: unknown): { key: string; value: ReactNode }[] {
  if (v !== null && typeof v === "object" && !Array.isArray(v)) {
    return Object.entries(v as Record<string, unknown>).map(([k, val]) => ({
      key: k, value: typeof val === "string" ? val : JSON.stringify(val),
    }));
  }
  return [{ key: "value", value: typeof v === "string" ? v : JSON.stringify(v) }];
}

/** IDs longer than 28 chars are truncated in the middle (DESIGN.md §5 MonoId). */
export const MONO_MAX = 28;

export function truncateMiddle(v: string, max = MONO_MAX): string {
  if (v.length <= max) return v;
  const keep = max - 1;
  return `${v.slice(0, Math.ceil(keep / 2))}…${v.slice(v.length - Math.floor(keep / 2))}`;
}
