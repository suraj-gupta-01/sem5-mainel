// The fixture is signed by the Python Keyring: this proves both sides sign the same canonical bytes.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'fs';
import { join } from 'path';
import { checkEndorsement, checkTransition, ConflictError, LedgerEvent, requiredSigners } from './policy';

const fx = JSON.parse(readFileSync(join(__dirname, '..', 'test', 'fixture.json'), 'utf8'));
const ev = fx.event as LedgerEvent;

test('python-signed reassign verifies in chaincode', () => {
    checkEndorsement(ev, fx.keys);
});

test('reassign needs both owners and the platform', () => {
    assert.deepEqual([...requiredSigners(ev)].sort(), ['platform', 'tenant:F1', 'tenant:F2']);
    const noOld = { ...ev, signers: ev.signers.filter(([k]) => k !== 'tenant:F1') };
    assert.throws(() => checkEndorsement(noOld, fx.keys), /missing signatures: tenant:F1/);
});

test('changing the body after signing fails', () => {
    assert.throws(() => checkEndorsement({ ...ev, owner_tenant: 'F3' }, fx.keys), /bad signature/);
});

test('names are refused: doc_ref must be a hash', () => {
    assert.throws(() => checkEndorsement({ ...ev, doc_ref: 'F1-SOP-014' }, fx.keys), /hashes only/);
});

test('transitions must start from the attested state', () => {
    const last = { ...ev, event: 'grant', policy_version: 2, acl_hash: ev.prev_acl_hash as string, owner_tenant: 'F1' };
    checkTransition([last], ev);                                  // fixture: prev_version 2, prev owner F1
    assert.throws(() => checkTransition([{ ...last, policy_version: 5 }], ev), ConflictError);
    assert.throws(() => checkTransition([], ev), /must be register/);
    assert.throws(() => checkTransition([last], { ...ev, event: 'register' }), /already registered/);
});
