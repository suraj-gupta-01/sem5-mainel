# Changelog

Format: [Keep a Changelog](https://keepachangelog.com); commits follow Conventional Commits.

## [Unreleased] — Phase 0: harden the core

### Security
- Ed25519 replaces HMAC for index hints; the signed message now binds `chunk_id|doc_id|tenant|policy_version`
  (PRD L6.2). Gateway and reconciler hold only the public key (`Verifier`).
- `Settings(env != "dev")` refuses the default signing seed and token key (defect 5, L6.3).
- `/ingest` requires the `admin` role of the owning tenant; `platform_admin` can no longer upload tenant
  content (defect 2, L6.4).

### Fixed
- Re-ingesting a shorter document no longer quarantines it: stale index points are deleted before
  content is replaced (defect 1, L2.8; revision bump follows with L5.1 in Phase 2).
- Bounded mode with T = 0 behaves as strong; bounded timing uses `time.perf_counter()` (defect 3).
- Wrong-typed payload fields are treated as missing (fail closed); bad `/policy/grant|revoke|reassign`
  input returns 404/422 instead of 500; reassign to an empty ACL is rejected (defect 4).
- `owners_at_versions` issues one SQL query instead of one per (doc, version) pair (defect 6).

### Changed
- `Settings.hmac_key` renamed to `signing_seed`; `Signer.sign/verify` take `chunk_id` first.
- Ablation `test_f2_ablation_no_late_binding_leaks` now disables signatures too, since chunk-bound
  signatures also catch forged chunk→doc bindings.
- New dependency: `cryptography>=42`.
