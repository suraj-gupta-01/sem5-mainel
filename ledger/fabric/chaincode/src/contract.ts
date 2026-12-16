import { Context, Contract, Info, Transaction } from 'fabric-contract-api';
import { checkEndorsement, checkTransition, LedgerEvent } from './policy';

// Only the platform organisation may publish endorser keys; a key, once published, cannot be replaced.
const PLATFORM_MSP = process.env.PLATFORM_MSP ?? 'Org1MSP';

@Info({ title: 'OwnershipLedger', description: 'Hash-only document ownership and ACL history' })
export class OwnershipLedger extends Contract {
    private async keys(ctx: Context): Promise<Record<string, string>> {
        const raw = await ctx.stub.getState('keys');
        return raw.length ? JSON.parse(raw.toString()) : {};
    }

    @Transaction()
    public async RegisterKey(ctx: Context, keyId: string, publicHex: string): Promise<void> {
        if (ctx.clientIdentity.getMSPID() !== PLATFORM_MSP) {
            throw new Error('only the platform organisation registers endorser keys');
        }
        if (!/^[0-9a-f]{64}$/.test(publicHex)) {
            throw new Error('public key must be 32 bytes of hex');
        }
        const keys = await this.keys(ctx);
        if (keys[keyId] && keys[keyId] !== publicHex) {
            throw new Error(`key ${keyId} already registered; rotation is a separate, endorsed event`);
        }
        keys[keyId] = publicHex;
        await ctx.stub.putState('keys', Buffer.from(JSON.stringify(keys)));
    }

    @Transaction(false)
    public async GetKeys(ctx: Context): Promise<string> {
        return JSON.stringify(await this.keys(ctx));
    }

    @Transaction()
    public async Anchor(ctx: Context, eventJson: string): Promise<string> {
        const ev = JSON.parse(eventJson) as LedgerEvent;
        checkEndorsement(ev, await this.keys(ctx));
        checkTransition(await this.events(ctx, ev.doc_ref), ev);
        const seqKey = ctx.stub.createCompositeKey('seq', [ev.doc_ref]);
        const raw = await ctx.stub.getState(seqKey);
        const seq = raw.length ? parseInt(raw.toString(), 10) + 1 : 0;
        const key = ctx.stub.createCompositeKey('ev', [ev.doc_ref, seq.toString().padStart(8, '0')]);
        await ctx.stub.putState(key, Buffer.from(eventJson));
        await ctx.stub.putState(seqKey, Buffer.from(seq.toString()));
        ctx.stub.setEvent('anchored', Buffer.from(JSON.stringify({ doc_ref: ev.doc_ref, event: ev.event, seq })));
        return ctx.stub.getTxID();
    }

    private async events(ctx: Context, docRef: string): Promise<LedgerEvent[]> {
        const out: LedgerEvent[] = [];
        const it = await ctx.stub.getStateByPartialCompositeKey('ev', [docRef]);
        for (let r = await it.next(); !r.done; r = await it.next()) {
            out.push(JSON.parse(Buffer.from(r.value.value).toString('utf8')));
        }
        await it.close();
        return out;
    }

    @Transaction(false)
    public async History(ctx: Context, docRef: string): Promise<string> {
        return JSON.stringify(await this.events(ctx, docRef));
    }
}
