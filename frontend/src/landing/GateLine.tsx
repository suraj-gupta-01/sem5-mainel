/** The hero's moving part, drawn from the product itself: chunks the index proposes ride the line toward
 * the gateway. Most pass and are released; the ones whose labels lie, whose signature broke or whose owner
 * never granted access stop at the gate and drop out with the reason the decision engine would give.
 * Document IDs and reason codes are the backend's own vocabulary (demo corpus + Reason enum). */

interface Chunk { id: string; reason?: string; lane: number; delay: number }

const CHUNKS: Chunk[] = [
  { id: "F2-D000-c000", lane: 0, delay: 0 },
  { id: "F1-D000-c000", reason: "TAMPER", lane: 1, delay: 1.6 },
  { id: "F2-D001-c000", lane: 2, delay: 3.1 },
  { id: "F3-D002-c000", reason: "POLICY", lane: 0, delay: 4.4 },
  { id: "F2-D002-c000", lane: 1, delay: 5.9 },
  { id: "F1-D003-c000", reason: "MISMATCH", lane: 2, delay: 7.3 },
  { id: "F2-D003-c000", lane: 0, delay: 8.8 },
  { id: "F2-D004-c000", reason: "STALE", lane: 1, delay: 10.2 },
];

export function GateLine() {
  return (
    <div className="gate" aria-hidden>
      <div className="gate__lanes">
        {[0, 1, 2].map((l) => <span key={l} className="gate__lane" style={{ "--lane": l } as React.CSSProperties} />)}
      </div>
      <div className="gate__post">
        <span className="gate__post-label">gateway</span>
      </div>
      <span className="gate__side gate__side--in">index proposes</span>
      <span className="gate__side gate__side--out">released</span>
      {CHUNKS.map((c, i) => (
        <span key={c.id} className={c.reason ? "chunk chunk--deny" : "chunk"} data-lane={c.lane} data-n={i + 1}
          style={{ "--lane": c.lane, "--delay": `${c.delay}s`, "--i": i } as React.CSSProperties}>
          <span className="chunk__id">{c.id}</span>
          {c.reason ? <span className="chunk__reason">{c.reason}</span> : null}
        </span>
      ))}
    </div>
  );
}
