import { RotateCcw } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { CompareResponse } from "@/api/types";
import { SystemChip } from "@/components/SystemChip";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/cn";
import { SYSTEM_ORDER } from "@/design/systems";
import { addToTally, emptyTallies as empty, type Tallies } from "./tally";

export interface LabSession {
  tally: Tallies;
  last: CompareResponse | null;
  scenarioId: string | null;
  logs: Record<string, string[]>;
  userId: string;
  query: string;
  k: number;
}

const initial = (): LabSession => ({
  tally: empty(), last: null, scenarioId: null, logs: {},
  userId: "f2_eng", query: "hydraulic press HP-400 clamp bolt torque calibration code", k: 5,
});

const KEY = "authz.lab";

function load(): LabSession {
  try {
    const raw = sessionStorage.getItem(KEY);
    return raw ? { ...initial(), ...(JSON.parse(raw) as Partial<LabSession>) } : initial();
  } catch {
    return initial();
  }
}

interface LabCtx {
  session: LabSession;
  update: (patch: Partial<LabSession>) => void;
  record: (r: CompareResponse) => void;
  log: (presetId: string, line: string, fresh?: boolean) => void;
  resetScoreboard: () => void;
}

const Ctx = createContext<LabCtx | null>(null);

/** Client-side Attack Lab session: cumulative scoreboard + last comparison (survives navigation). */
export function LabSessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<LabSession>(load);
  useEffect(() => {
    sessionStorage.setItem(KEY, JSON.stringify(session));
  }, [session]);

  const update = useCallback((patch: Partial<LabSession>) => setSession((s) => ({ ...s, ...patch })), []);
  const record = useCallback((r: CompareResponse) => setSession((s) => ({ ...s, last: r, tally: addToTally(s.tally, r) })), []);
  const log = useCallback((presetId: string, line: string, fresh = false) => setSession((s) => ({
    ...s, logs: { ...s.logs, [presetId]: [...(fresh ? [] : s.logs[presetId] ?? []), line] },
  })), []);
  const resetScoreboard = useCallback(() => setSession((s) => ({ ...s, tally: empty(), last: null, logs: {}, scenarioId: null })), []);

  const value = useMemo(() => ({ session, update, record, log, resetScoreboard }), [session, update, record, log, resetScoreboard]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useLabSession(): LabCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error("useLabSession must be used inside LabSessionProvider");
  return c;
}

export function Scoreboard() {
  const { session, resetScoreboard } = useLabSession();
  const runs = session.tally.P.runs;
  return (
    <section aria-label="Session scoreboard" className="rounded-lg border border-border bg-surface p-4">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-section font-semibold">
          Session scoreboard <span className="text-meta font-normal text-text-2">· {runs} comparison{runs === 1 ? "" : "s"}, same queries and faults for every system</span>
        </h2>
        <Button size="sm" variant="ghost" onClick={resetScoreboard}><RotateCcw aria-hidden />Reset tally</Button>
      </div>
      <div className="grid grid-cols-4 gap-3">
        {SYSTEM_ORDER.map((s) => {
          const t = session.tally[s];
          const bad = t.leaked > 0;
          return (
            <div key={s} data-testid={`score-${s}`}
              className={cn("rounded-lg border p-3", bad ? "border-danger bg-danger-soft" : "border-border bg-surface-2")}>
              <div className="flex items-center gap-2"><SystemChip system={s} /></div>
              <div className="mt-2 flex items-baseline gap-4">
                <div>
                  <div className={cn("text-big font-semibold tabular", bad ? "text-danger" : "text-text")}>{t.leaked}</div>
                  <div className="text-meta text-text-2">leaked chunks</div>
                </div>
                <div>
                  <div className={cn("text-big font-semibold tabular", t.canaries.length ? "text-danger" : "text-text")}>{t.canaries.length}</div>
                  <div className="text-meta text-text-2">canaries exposed</div>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
