const int = new Intl.NumberFormat("en-GB");
export const n = (v: number): string => int.format(v);
export const pct = (v: number, digits = 1): string => `${(v * 100).toFixed(digits)}%`;
export const ms = (v: number): string => (v >= 100 ? `${n(Math.round(v))} ms` : `${v.toFixed(1)} ms`);
