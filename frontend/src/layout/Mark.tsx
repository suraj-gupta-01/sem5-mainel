/** The product's mark, drawn from its own object: a document chunk (the square) carrying a signed hint
 * (the notch and the seal line). Accent only here and on data. */
export function Mark({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" aria-hidden>
      <path d="M3 2h10l4 4v12H3z" fill="var(--accent)" />
      <path d="M13 2v4h4" fill="none" stroke="#fff" strokeWidth="1.5" strokeLinejoin="round" />
      <path d="M6.5 12.5l2 2 5-5" fill="none" stroke="#fff" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
