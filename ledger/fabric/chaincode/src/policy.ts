// Endorsement rules, mirrored from src/authz_rag/ledger.py (required_signers, check_endorsement).
// Kept free of Fabric imports so it can be unit-tested with node:test.
import { createPublicKey, verify } from 'crypto';

export const EVENTS = ['register', 'revise', 'grant', 'revoke', 'reassign', 'retire', 'quarantine', 'recover'];
export const PLATFORM = 'platform';

export interface LedgerEvent {
    doc_ref: string;
    event: string;
    owner_tenant: string;
    policy_version: number;
    acl_hash: string;
    revision_hash: string | null;
    epoch: number;
    ts: string;
    prev_owner: string | null;
    prev_version: number | null;
    prev_acl_hash: string | null;
    signers: [string, string][];
}

const tenantKey = (t: string) => `tenant:${t}`;

export function requiredSigners(ev: LedgerEvent): Set<string> {
    if (ev.event === 'reassign') {
        return new Set([tenantKey(ev.prev_owner ?? ''), tenantKey(ev.owner_tenant), PLATFORM]);
    }
    if (['register', 'revise', 'grant'].includes(ev.event)) {
        return new Set([tenantKey(ev.owner_tenant), PLATFORM]);
    }
    return new Set([PLATFORM]);
}

// Same bytes as Python's json.dumps(body, sort_keys=True, separators=(",", ":")) for ASCII fields.
export function canonicalBody(ev: LedgerEvent): Buffer {
    const { signers, ...body } = ev;
    const sorted: Record<string, unknown> = {};
    for (const k of Object.keys(body).sort()) {
        sorted[k] = (body as Record<string, unknown>)[k];
    }
    return Buffer.from(JSON.stringify(sorted), 'utf8');
}

function ed25519Key(publicHex: string) {
    // DER SubjectPublicKeyInfo prefix for a raw 32-byte Ed25519 key.
    const der = Buffer.concat([Buffer.from('302a300506032b6570032100', 'hex'), Buffer.from(publicHex, 'hex')]);
    return createPublicKey({ key: der, format: 'der', type: 'spki' });
}

export function checkEndorsement(ev: LedgerEvent, keys: Record<string, string>): void {
    if (!EVENTS.includes(ev.event)) {
        throw new Error(`unknown event ${ev.event}`);
    }
    if (!/^[0-9a-f]{64}$/.test(ev.doc_ref) || !/^[0-9a-f]{64}$/.test(ev.acl_hash)) {
        throw new Error('doc_ref and acl_hash must be SHA-256 hex (hashes only, never names)');
    }
    const body = canonicalBody(ev);
    const have = new Set<string>();
    for (const [keyId, sig] of ev.signers) {
        const pk = keys[keyId];
        if (!pk) {
            throw new Error(`unknown signer ${keyId}`);
        }
        if (!verify(null, body, ed25519Key(pk), Buffer.from(sig, 'hex'))) {
            throw new Error(`bad signature from ${keyId}`);
        }
        have.add(keyId);
    }
    const missing = [...requiredSigners(ev)].filter((k) => !have.has(k)).sort();
    if (missing.length) {
        throw new Error(`missing signatures: ${missing.join(',')}`);
    }
}

export class ConflictError extends Error {}

// Compare-and-swap on the attested state (mirrors check_transition in ledger.py): an event must start
// from the ledger's latest attested version and ACL hash, so a registry edited outside the ledgered
// path cannot be laundered by the next legitimate change.
export function checkTransition(history: LedgerEvent[], ev: LedgerEvent): void {
    if (history.length === 0) {
        if (ev.event !== 'register') {
            throw new ConflictError('first event of a document must be register');
        }
        return;
    }
    if (ev.event === 'register') {
        throw new ConflictError('document already registered');
    }
    const last = history[history.length - 1];
    if (ev.prev_version !== last.policy_version || ev.prev_acl_hash !== last.acl_hash) {
        throw new ConflictError("event does not start from the ledger's attested state");
    }
    if (ev.event === 'reassign' && ev.prev_owner !== last.owner_tenant) {
        throw new ConflictError('reassign prev_owner is not the attested owner');
    }
}
