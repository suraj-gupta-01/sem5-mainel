import { ArrowRight, Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useHealth } from "@/api/queries";
import { useAuth } from "@/auth/useAuth";
import { FAULTS, FAULT_NAMES, RATES, config, faultTotal, totals } from "@/evaluation/data";
import { GateLine } from "@/landing/GateLine";
import { Mark } from "@/layout/Mark";
import "@/landing/landing.css";

const HEADLINE: (string | { em: string })[] = ["Metadata", "is", "a", "hint.", { em: "Authorization" }, "is", "a", "decision."];

const STEPS = [
  { title: "Filter as a hint", body: <>The tenant filter narrows the search, nothing more. A label in the index is never taken as permission.</> },
  { title: "Over-fetch", body: <>The gateway asks the index for <code>k·m</code> candidates so that denials do not starve the answer.</> },
  { title: "Re-authorize each chunk", body: <>Every candidate is checked against the trusted policy registry. Deny by default, with a reason code.</> },
  { title: "Bind content late", body: <>Text is fetched only after the decision, and only if the chunk still belongs to the document it claims.</> },
  { title: "Fail closed", body: <>If the registry cannot answer, the request returns 503 and releases nothing. Inconsistencies go to quarantine.</> },
];

/** Columns of the fault table, in DESIGN.md order with the fail-open B3 variant beside B3. */
const TABLE_SYSTEMS = ["B1", "B2", "B3", "B3-open", "P"] as const;
const TABLE_HEADS: Record<string, string> = { B1: "B1", B2: "B2", B3: "B3", "B3-open": "B3 fail-open", P: "This layer" };
/** How this layer handles each fault (README, "What the tests establish"). The counts come from the study. */
const HOW_P: Record<string, string> = {
  F1: "quarantined at ingest",
  F2: "TAMPER, quarantined",
  F3: "denied on the next request",
  F4: "MISSING or POLICY, quarantined",
  F5: "503, nothing released",
};

const QUESTIONS = [
  { q: "Why not just trust the tenant field in the vector index?",
    a: "Because the index is written by a pipeline, and pipelines mislabel, drop fields and get tampered with. The index can say where to look. Only the policy registry can say who may read." },
  { q: "What happens when the policy registry is down?",
    a: "The gateway fails closed. The request returns 503 with the reason, and not a single chunk of text leaves the content store. A baseline that falls back to metadata filtering leaks in the same situation." },
  { q: "How quickly does a revoked permission take effect?",
    a: "In strong mode, on the very next request: the decision cache is keyed by the policy epoch, so any change invalidates it. In bounded mode, within the configured staleness window T." },
  { q: "What goes into quarantine?",
    a: "Any document whose index metadata disagrees with the registry: a mismatched owner, a broken signature, missing fields or an orphaned chunk. It stays out of answers until it is rebuilt from the content store." },
  { q: "Does the audit log keep document text?",
    a: "No. Every decision is logged with its subject, chunk, reason and policy epoch, but never the text itself. Text only leaves through the gateway." },
];

function Faq() {
  const [open, setOpen] = useState<number | null>(0);
  return (
    <div>
      {QUESTIONS.map((item, i) => (
        <div key={item.q} className="q" data-open={open === i}>
          <button type="button" aria-expanded={open === i} aria-controls={`q-${i}`} onClick={() => setOpen(open === i ? null : i)}>
            <span className="serif">{item.q}</span>
            <Plus aria-hidden size={18} strokeWidth={1.5} />
          </button>
          <div className="q__body" id={`q-${i}`} role="region"><div><p>{item.a}</p></div></div>
        </div>
      ))}
    </div>
  );
}

function LiveStatus() {
  const { data, error } = useHealth();
  const state = error ? "down" : data?.status === "ok" ? "ok" : data ? "down" : "idle";
  const text = error ? "Backend unreachable. Start it on :8000 to open the console."
    : data?.status === "ok" ? `Live backend: registry reachable, policy epoch ${data.epoch}`
    : data ? "Live backend: failing closed" : "Checking the backend";
  return <p className="hero__status fade-in" style={{ "--d": "1.1s" } as React.CSSProperties} data-state={state} role="status"><i aria-hidden />{text}</p>;
}

export function Landing() {
  const { subject } = useAuth();
  const consoleHref = subject ? "/ask" : "/signin";
  const ours = totals("P");
  const tally = [
    { key: "P", label: "Gateway, this system", ...ours },
    { key: "B1", label: "B1, trusts the index label", ...totals("B1") },
    { key: "B2", label: "B2, metadata filter only", ...totals("B2") },
    { key: "B3-open", label: "B3, cached check failing open", ...totals("B3-open") },
  ];
  return (
    <div className="landing">
      <header className="l-nav">
        <div className="wrap">
          <Link to="/" className="l-brand"><Mark size={22} tone="cream" />AuthZ Integrity</Link>
          <nav className="l-links" aria-label="Sections">
            <a href="#how">How it works</a>
            <a href="#evidence">Evidence</a>
            <a href="#questions">Questions</a>
          </nav>
          <Link to={consoleHref} className="l-btn l-btn--cream l-btn--sm l-cta">Open the console</Link>
        </div>
      </header>

      <main>
        <section className="hero">
          <div className="hero__photo"><img src="/hero/factory-line.jpg" alt="" {...{ fetchpriority: "high" }} /></div>
          <div className="hero__shade" />
          <div className="wrap hero__body">
            <h1 className="serif stagger" aria-label="Metadata is a hint. Authorization is a decision.">
              {HEADLINE.map((part, i) => {
                return typeof part === "string"
                  ? <span key={i} aria-hidden style={{ "--i": i } as React.CSSProperties}>{part}&nbsp;</span>
                  : <span key={i} aria-hidden style={{ "--i": i } as React.CSSProperties}><em>{part.em}</em>&nbsp;</span>;
              })}
            </h1>
            <p className="hero__sub fade-in" style={{ "--d": "0.75s" } as React.CSSProperties}>
              An authorization-integrity layer for multi-tenant industrial RAG. Every chunk the index proposes is
              re-checked against a trusted policy registry before its text is released, and when that check cannot
              run, nothing is released at all.
            </p>
            <div className="hero__actions fade-in" style={{ "--d": "0.9s" } as React.CSSProperties}>
              <Link to={consoleHref} className="l-btn l-btn--cream">Open the console</Link>
              <a href="#how" className="l-btn l-btn--ghost">See how it decides <ArrowRight aria-hidden size={16} /></a>
            </div>
            <LiveStatus />
          </div>
          <div className="wrap"><GateLine /></div>
        </section>

        <section className="sec">
          <div className="wrap story">
            <h2 className="serif">Shared indexes leak when a <em>label</em> lies.</h2>
            <div>
              <p>Factories share one retrieval stack. Each chunk in the vector index carries a tenant label, and most
                systems filter on that label and call it access control.</p>
              <p>But the label was written by an ingestion pipeline. <strong>Mislabel one document, tamper with one
                field, or let a cache outlive a revocation</strong>, and another factory's maintenance procedure lands in
                your answer.</p>
              <p>This layer treats index metadata as an untrusted hint and decides again, for every chunk, every time.</p>
            </div>
          </div>
        </section>

        <section className="sec" id="how" style={{ paddingTop: 0 }}>
          <div className="wrap">
            <h2 className="serif">Five steps between the index and the <em>answer</em>.</h2>
            <ol className="steps">
              {STEPS.map((s) => (
                <li key={s.title}><h3 className="serif">{s.title}</h3><p>{s.body}</p></li>
              ))}
            </ol>
          </div>
        </section>

        <section className="band" aria-label="Principle">
          <img src="/hero/factory-line.jpg" alt="" loading="lazy" />
          <div className="wrap">
            <blockquote className="serif">
              When authorization cannot be established, the right answer is <em>no answer</em>.
              <cite>The fail-closed rule the gateway enforces on every request</cite>
            </blockquote>
          </div>
        </section>

        <section className="sec" id="evidence">
          <div className="wrap">
            <h2 className="serif">Break it on purpose, then <em>count</em> what leaked.</h2>
            <p className="lede">Five fault families are injected into the same corpus and the same questions are asked
              of four systems, B3 in both its fail-closed and fail-open settings. Every number below is computed from the
              committed study, summed over the {RATES.length} injection rates.</p>
            <div className="paper">
              <p className="lede-ink">Across {config.tenants} tenants, {config.docs_per_tenant} documents each and {config.seeds.length} seeds,
                every query of the study, clean and faulted:</p>
              <div className="tally">
                {tally.map((t) => (
                  <div key={t.key} className={t.key === "P" ? "is-ours" : t.leaks > 0 ? "is-leak" : undefined}>
                    <b>{t.leaks.toLocaleString()}</b>
                    <span>leaking queries of {t.n.toLocaleString()}<br />{t.label}</span>
                  </div>
                ))}
              </div>
              <div className="tscroll">
                <table className="ftable">
                  <thead>
                    <tr>
                      <th scope="col">Fault</th><th scope="col">What was broken</th>
                      {TABLE_SYSTEMS.map((s) => <th key={s} scope="col">{TABLE_HEADS[s]}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {FAULTS.map((f) => (
                      <tr key={f}>
                        <td>{f}</td>
                        <td>{FAULT_NAMES[f]}</td>
                        {TABLE_SYSTEMS.map((s) => {
                          const c = faultTotal(f, s);
                          return (
                            <td key={s} className={s === "P" ? "ours" : c.leaks > 0 ? "leak" : undefined}>
                              <span className="tabular">{c.leaks.toLocaleString()}</span>
                              <span className="muted"> of {c.n.toLocaleString()}</span>
                              {s === "P" ? <span className="how">{HOW_P[f]}</span> : null}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </section>

        <section className="sec" id="questions" style={{ paddingTop: 0 }}>
          <div className="wrap faq">
            <h2 className="serif">Questions a reviewer <em>asks</em>.</h2>
            <Faq />
          </div>
        </section>

        <section className="sec close" style={{ paddingTop: 0 }}>
          <div className="wrap">
            <h2 className="serif">Ask as an engineer. Then try to <em>break</em> it.</h2>
            <p className="lede">Pick a persona from any factory, ask a question, and watch every candidate pass or stop
              at the gateway. Relabel a document or take the registry down from the same screen.</p>
            <div className="hero__actions"><Link to={consoleHref} className="l-btn l-btn--cream">Open the console</Link></div>
          </div>
        </section>
      </main>

      <footer className="foot">
        <div className="wrap">
          <span>Beyond Metadata Filtering: an authorization-integrity layer for secure multi-tenant industrial RAG. Photograph from Unsplash.</span>
          <nav aria-label="Footer">
            <Link to={consoleHref}>Console</Link>
            <Link to="/evaluation">Evaluation</Link>
            <a href="#how">How it works</a>
          </nav>
        </div>
      </footer>
    </div>
  );
}
