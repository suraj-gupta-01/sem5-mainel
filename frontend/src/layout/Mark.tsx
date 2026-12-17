/** The product's mark, drawn from its own object: a document chunk (the square) carrying a signed hint
 * (the notch and the seal line). Ink on paper in the console, cream on ink on the landing page. */
export function Mark({ size = 20, tone = "ink" }: { size?: number; tone?: "ink" | "cream" }) {
  const fill = tone === "ink" ? "var(--text)" : "var(--cream)";
  const cut = tone === "ink" ? "var(--surface)" : "var(--ink)";
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" aria-hidden>
      <path d="M3 2h10l4 4v12H3z" fill={fill} />
      <path d="M13 2v4h4" fill="none" stroke={cut} strokeWidth="1.5" strokeLinejoin="round" />
      <path d="M6.5 12.5l2 2 5-5" fill="none" stroke={cut} strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
