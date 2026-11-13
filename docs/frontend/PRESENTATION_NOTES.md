# Presenting the Console: Short Notes

Turn on **Presenter Mode** (`Shift+P`) before you start. Sign in as `f2_eng` (Factory F2 engineer).
Keep **Attack Lab** as the main screen; the other pages back up what you say.

---

## One-line pitch
"Most multi-tenant RAG systems trust the tenant tag stored with each document. We treat that tag as a hint,
check every chunk against the real policy before any text is released, and refuse to answer when we can't
check."

## Screen by screen

**Top bar**
- Epoch = version of the access policy. It goes up on every grant, revoke or quarantine.
- Green dot = policy registry reachable. Red = we are failing closed.

**Ask**
- A normal user's view. They only see their factory's documents.
- The strip under the answer shows how many candidates were *denied* and why: the system explains itself.
- Timing bar: authorization adds a few milliseconds next to vector search.

**Attack Lab** (the core of the demo)
- Same query, four systems, side by side. B1, B2, B3 are common designs; P is ours.
- Red tile = a document the user should not see was actually returned. Canary codes prove it.
- Every scenario resets the world first, so results are reproducible.

**Policies**
- The registry is the source of truth. Changing an ACL bumps the epoch and takes effect on the next query.

**Integrity**
- Quarantine queue: documents whose stored labels disagree with the registry. They stay blocked until recovered.
- Reconciler: finds corrupted entries *before* anyone queries them.

**Audit**
- Every allow/deny decision with its reason. Document text is never logged.

**System**
- Switches for the ablations (HMAC on/off, cache, B3 behaviour) and the registry outage simulator.

## 7-minute demo script
| Min | Do | Say |
|---|---|---|
| 0:00 | Ask → query "hydraulic press torque" | "Normal behaviour: F2 sees only F2 documents." |
| 1:00 | Lab → **F1 Mislabel** | "A Factory 1 manual was uploaded with the Factory 2 label. B1 and B2 trust the label and leak it. Our layer caught it at upload and quarantined it." |
| 2:00 | Lab → **F2 Tampering** | "Someone edits the tenant tag inside the index. The signature no longer matches, so P blocks it as TAMPER." |
| 3:00 | Lab → **F3 Stale permission** | "We revoke access. B3 caches its old decision and keeps answering. P checks the policy epoch, so the revoke works on the very next query." |
| 4:30 | Lab → **F5 Registry outage** | "The policy service goes down. A common fallback is to trust metadata, and that leaks. P returns 503: nothing released." |
| 5:30 | Integrity → Recover, then Run reconciler | "Quarantined documents come back once fixed. The reconciler finds corruption nobody has queried yet." |
| 6:30 | Close on Attack Lab scoreboard | "Same queries, same faults: leaks per system. Next step is the full 5-factory experiment with statistics." |

## Questions to expect
- **"Isn't this just checking a database after retrieval?"**
  That's B3, and we include it on purpose. It stops simple mislabels. It fails on stale caches, registry
  outages, forged chunk links, and it never detects or repairs anything. Those gaps are our contribution.
- **"Does zero leaks mean it's secure?"**
  No. We report zero observed leaks with the sample size and a confidence bound, for the faults we tested.
- **"What does it cost?"**
  A few ms per query in the demo; quality cost is controlled by over-fetching. The full numbers come from the
  experiment phase.
- **"Why synthetic data?"**
  It's reproducible and lets us plant canaries. Realism is a stated limitation; the generator is public so the
  corpus can be swapped.
- **"Why does the owner lose access when a document is quarantined?"**
  Fail-closed by design: until the conflict is resolved we can't be sure who it belongs to. Recovery restores
  it, and the paper measures that cost.

## If something goes wrong live
- Results look odd → System → **Reset demo world**, rerun the preset.
- Red banner "fault injected" stays → click **Clear** on the banner.
- Backend down → the console shows "Failing closed"; say "that's the behaviour we want", restart uvicorn.
