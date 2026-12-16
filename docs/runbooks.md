# Runbooks

Each alert in `deploy/prometheus/alerts.yml` links here. Traces are in Jaeger (service `authz-rag`,
operation `ask`); every answer's log line carries its `request_id`, chunk ids, deny reasons and versions.

## Canary leak
`CanaryLeak`: an answer contained a canary string from a document the asker may not read. This should
be impossible; treat it as a security incident.
1. Freeze answers for the tenant pair if possible (revoke the shared grant, or stop the API).
2. Find the request: `SELECT * FROM audit_events WHERE kind = 'canary_hit'`; open its trace and log line.
3. Check `released` vs the registry for that request; run `POST /v1/ledger/reconcile` and `POST /reconcile`.
4. Write up the path and add a regression test before reopening.

## TAMPER spike
`IntegrityViolation`: index entries disagree with the registry (forged signature, relabelled tenant,
forged chunk binding). Affected documents are already quarantined and nothing was released.
1. Freeze ingest (stop upload traffic) so no further entries are written.
2. `POST /reconcile` to find corrupted entries nobody has queried yet.
3. `POST /quarantine/{doc_id}/recover` for each open item: recovery rebuilds entries from the content store.
4. If many documents are hit, rebuild the whole index instead: `POST /v1/index/rebuild` (blue-green).
5. Find who had write access to Qdrant; rotate its credentials.

## Ledger mismatch
`LedgerMismatch`: the registry disagrees with the ownership ledger (owner, version, ACL hash, status or
content hash), or a change was refused because it started from a state the ledger never attested.
1. `GET /v1/ledger/verify/{doc_id}`: the `diff` names the fields; `history` shows the attested events.
2. Compare with `policy_changes` for the document: an edit missing there was made outside the API.
3. Restore the registry to the ledger's attested ACL and owner, then re-apply any legitimate change
   through the API so it is anchored. `recover` refuses while the registry and ledger disagree.
4. Nightly full check: schedule `POST /v1/ledger/reconcile` (platform token), for example
   `0 2 * * * curl -fsS -X POST -H "Authorization: Bearer $PLATFORM_TOKEN" https://host/v1/ledger/reconcile`.

## Fail-closed 503s rising
The registry (or epoch source) is unavailable, so the gateway releases nothing. Check `/health`, the
registry database and its disk; answers resume on their own once it is back. Ledger outages never cause
503s on `/v1/ask`; queued ledger events flush on the next reconcile.

## Wrong or stale answer
1. Find the `request_id` (shown to the user) and open its trace and log line: which chunks were cited,
   their scores, prompt and model versions.
2. Stale: check `freshness_warnings` and the document's revisions (`/v1/documents/{id}/revisions`); upload
   the current revision. Wrong source preferred: check `doc_type` and authority.
3. Faithfulness drop: compare the prompt and model versions with the last good release; roll back the
   prompt in `versions.yaml` if it changed.

## Bad index
After a rebuild or embedder change, if quality drops or queries fail: `POST /v1/index/rollback` switches
the serving alias back to the previous build in one step.
