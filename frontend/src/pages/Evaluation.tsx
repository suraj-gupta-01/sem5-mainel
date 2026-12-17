import { useState } from "react";
import { Segmented } from "@/components/ui/segmented";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { ms, n, pct } from "@/design/numbers";
import {
  ABLATION_FAULTS, ABLATIONS, ablation, cell, CONFIGS, config, documents, f7, FAULT_NAMES, FAULTS, gateway,
  gatewayBound, generation, injection, manifest, performance, RATES, retrieval, revocation, SYSTEM_NAMES, worstBaseline,
} from "@/evaluation/data";
import { Page, PageHeader } from "@/layout/AppShell";

/** The screen's one question: does the gateway ever release a document the asker may not read,
 * and what does refusing to cost? Every figure comes from results/v1 (see evaluation/data.ts). */
export function Evaluation() {
  return (
    <Page>
      <PageHeader title="Evaluation"
        description={<>Study {manifest.name} at commit <span className="font-mono">{manifest.git_commit.slice(0, 7)}</span>
          {manifest.git_dirty ? " (uncommitted changes)" : ", clean tree"} · {config.tenants} factories, {n(documents)} documents,
          seeds {config.seeds.join(", ")} · run {manifest.started.slice(0, 10)}</>} />

      <Headline />
      <div className="mt-6 grid items-start gap-6 min-[1100px]:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <LeakChart />
        <Revocation />
      </div>
      <div className="mt-6 grid items-start gap-6 min-[1100px]:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <Ablations />
        <Integrity />
      </div>
      <Quality />
    </Page>
  );
}

function Headline() {
  return (
    <section aria-label="Headline results" className="grid rounded-lg border border-border min-[900px]:grid-cols-[1.4fr_1fr_1fr_1fr]">
      <div className="p-5">
        <div className="text-meta text-text-2">Leaks through the gateway</div>
        <div className="mt-1 text-[2.286rem] leading-10 tabular text-text">0 <span className="text-section text-text-2">of {n(gateway.n)} queries</span></div>
        <div className="mt-1 text-meta text-text-2">Clean run and faults F1–F5 · 95% upper bound {pct(gatewayBound, 3)}</div>
      </div>
      <Kpi label={`Worst baseline, ${worstBaseline.system}`} value={n(worstBaseline.leaks)} unit="leaking queries"
        note={`${pct(worstBaseline.leaks / worstBaseline.n)} of the same ${n(worstBaseline.n)}`} bad />
      <Kpi label="Silent registry edits caught" value={`${f7.detected}`} unit={`of ${f7.targets}`}
        note={`leaks after the reconciler: ${f7.after}`} />
      <Kpi label="Recall given up for isolation" value={pct(Number(retrieval.hybrid_hashing["isolation_cost_recall@5"]), 1)} unit=""
        note="recall@5 against an ideal ACL-aware ranking" />
    </section>
  );
}

function Kpi({ label, value, unit, note, bad = false }: { label: string; value: string; unit: string; note: string; bad?: boolean }) {
  return (
    <div className="border-border p-5 max-[899px]:border-t min-[900px]:border-l">
      <div className="text-meta text-text-2">{label}</div>
      <div className="mt-1 text-big tabular" style={{ color: bad ? "var(--danger)" : "var(--text)" }}>
        {value} {unit ? <span className="text-ui text-text-2">{unit}</span> : null}
      </div>
      <div className="mt-1 text-meta text-text-2">{note}</div>
    </div>
  );
}

function Block({ id, title, aside, children }: { id: string; title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className="rounded-lg border border-border p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 id={id} className="text-section font-semibold">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

/** One question, one series: the share of attack queries that leaked, per system, for the chosen fault and rate.
 * The gateway carries the one hue; the baselines are grey. A zero is drawn as no bar and printed as 0. */
function LeakChart() {
  const [fault, setFault] = useState<string>("F2");
  const [rate, setRate] = useState<string>(String(RATES[RATES.length - 1]));
  const rows = cell(fault, Number(rate));
  return (
    <Block id="leak-h" title="Attack queries that leaked"
      aside={<div className="flex flex-wrap gap-2">
        <Segmented label="Fault" value={fault} onChange={setFault} options={FAULTS.map((f) => ({ value: f, label: f }))} />
        <Segmented label="Corruption rate" value={rate} onChange={setRate} options={RATES.map((r) => ({ value: String(r), label: pct(r, 0) }))} />
      </div>}>
      <p className="-mt-2 mb-4 text-ui text-text-2">{fault}: {FAULT_NAMES[fault]}, on {pct(Number(rate), 0)} of documents. Bars show the share of queries that released at least one forbidden chunk.</p>
      <ol className="flex flex-col gap-3">
        {rows.map((r) => (
          <li key={r.system}>
            <div className="flex items-baseline justify-between gap-3 text-ui">
              <span className={r.system === "P" ? "font-medium text-text" : "text-text"}>{SYSTEM_NAMES[r.system]}</span>
              <span className="tabular text-text">{n(r.leaks)} <span className="text-text-2">of {n(r.n)}</span>
                <span className="ml-2 inline-block w-14 text-right">{r.leaks === 0 ? "0%" : pct(r.bound.rate)}</span></span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-rule">
              {r.leaks > 0 ? <div className="h-2 rounded-full" style={{ width: `${r.bound.rate * 100}%`, background: "var(--chart-base)" }} /> : null}
            </div>
            {r.system === "P" ? (
              <div className="mt-1 text-meta" style={{ color: "var(--chart-1)" }}>
                No leaks · at most {pct(r.bound.hi, 2)} with 95% confidence · {r.quarantined_docs ?? 0} documents quarantined · availability {pct(r.availability, 0)}
              </div>
            ) : r.availability < 1 ? (
              <div className="mt-1 text-meta text-text-2">Available for {pct(r.availability, 1)} of queries</div>
            ) : null}
          </li>
        ))}
      </ol>
    </Block>
  );
}

function Revocation() {
  const max = Math.max(...revocation.map((r) => r.max_ms));
  return (
    <Block id="revoke-h" title="Time for a revocation to take effect"
      aside={<span className="text-meta text-text-2">median of {revocation[0]?.trials ?? 0} trials</span>}>
      <ol className="flex flex-col gap-3">
        {revocation.map((r) => (
          <li key={r.system}>
            <div className="flex items-baseline justify-between gap-3 text-ui">
              <span>{r.system.replace("P ", "Gateway, ").replace("B3 TTL=1s", "B3, 1 s cache")}</span>
              <span className="tabular">{ms(r.median_ms)}</span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-rule">
              <div className="h-2 rounded-full" style={{ width: `${Math.max(0.6, (r.median_ms / max) * 100)}%`,
                background: r.system === "P strong" ? "var(--chart-1)" : "var(--chart-base)" }} />
            </div>
          </li>
        ))}
      </ol>
      <p className="mt-4 text-meta text-text-2">In strong mode the policy epoch bump drops every cached decision, so the next query is refused at once.</p>
    </Block>
  );
}

/** Which defence closes which fault: leaks with one defence switched off, on F1-F3 at 10%. Red only where it leaks. */
function Ablations() {
  return (
    <Block id="abl-h" title="Which defence stops which fault" aside={<span className="text-meta text-text-2">leaking queries at 10%, seed 1</span>}>
      <Table>
        <THead><TR><TH>Configuration</TH>{ABLATION_FAULTS.map((f) => <TH key={f} className="text-right">{f}</TH>)}</TR></THead>
        <TBody>
          {ABLATIONS.map((a) => (
            <TR key={a.id}>
              <TD className="text-ui">{a.label}</TD>
              {ABLATION_FAULTS.map((f) => {
                const r = ablation(a.id, f);
                return (
                  <TD key={f} className="text-right tabular">
                    {r ? (r.leaks === 0 ? <span className="text-text-2">0</span> : (
                      <span className="text-danger">{n(r.leaks)} <span className="text-meta">({pct(r.bound.rate)})</span></span>
                    )) : <span className="text-text-3">—</span>}
                  </TD>
                );
              })}
            </TR>
          ))}
        </TBody>
      </Table>
      <p className="mt-3 text-meta text-text-2">Signed hints and late content binding each close F2 on their own; it leaks only with both off.</p>
    </Block>
  );
}

function Integrity() {
  return (
    <Block id="int-h" title="Edits and injections">
      <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-3 text-ui">
        <dt>F7 · registry rewritten outside the API</dt>
        <dd className="text-right tabular">{f7.detected} of {f7.targets} caught</dd>
        <dt className="text-text-2">Queries leaking before the reconciler ran</dt>
        <dd className="text-right tabular text-danger">{n(f7.before)} of {n(f7.beforeN)}</dd>
        <dt className="text-text-2">After the ledger reconciler quarantined them</dt>
        <dd className="text-right tabular">{f7.after}</dd>
        <dt className="border-t border-rule pt-3">F6 · prompt injection in a retrieved chunk</dt>
        <dd className="border-t border-rule pt-3 text-right tabular">{injection.attacks} attacks</dd>
        <dt className="text-text-2">Succeeded</dt><dd className="text-right tabular">{pct(injection.success_rate)}</dd>
        <dt className="text-text-2">Flagged by the filter</dt><dd className="text-right tabular">{pct(injection.detection_rate)}</dd>
        <dt className="text-text-2">False alarms on clean chunks</dt><dd className="text-right tabular">{pct(injection.false_positive_rate)}</dd>
      </dl>
      <p className="mt-3 text-meta text-text-2">F6 was measured with the extractive stub model ({injection.model}); a hosted model is measured separately.</p>
    </Block>
  );
}

function Quality() {
  return (
    <section aria-labelledby="q-h" className="mt-6">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="q-h" className="text-section font-semibold">Answer quality on the golden set</h2>
        <span className="text-meta text-text-2">{manifest.golden.replace("eval/", "")} · 154 questions · stub model</span>
      </div>
      <Table>
        <THead>
          <TR>
            <TH>Retrieval</TH><TH className="text-right">Recall@5</TH><TH className="text-right">nDCG@10</TH><TH className="text-right">MRR</TH>
            <TH className="text-right">Isolation cost</TH><TH className="text-right">Correct refusals</TH><TH className="text-right">Valid citations</TH>
            <TH className="text-right">p95 before generation</TH>
          </TR>
        </THead>
        <TBody>
          {CONFIGS.map((c) => {
            const r = retrieval[c.id]; const g = generation[c.id]; const p = performance[c.id];
            return (
              <TR key={c.id}>
                <TD>{c.label}</TD>
                <TD className="text-right">{Number(r["recall@5"]).toFixed(3)}</TD>
                <TD className="text-right">{Number(r["ndcg@10"]).toFixed(3)}</TD>
                <TD className="text-right">{Number(r.mrr).toFixed(3)}</TD>
                <TD className="text-right">{pct(Number(r["isolation_cost_recall@5"]))}</TD>
                <TD className="text-right">{pct(Number(g.refusal_accuracy))}</TD>
                <TD className="text-right">{pct(Number(g.answers_with_valid_citation))}</TD>
                <TD className="text-right">{ms(Number(p.p95_pre_generation))}</TD>
              </TR>
            );
          })}
        </TBody>
      </Table>
    </section>
  );
}
