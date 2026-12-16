// Minimal HTTP bridge: the Python FabricLedger adapter calls this; it submits to the OwnershipLedger
// chaincode with the platform organisation's identity. Paths default to fabric-samples/test-network.
import * as grpc from '@grpc/grpc-js';
import { connect, Contract, hash, signers } from '@hyperledger/fabric-gateway';
import * as crypto from 'crypto';
import { promises as fs } from 'fs';
import * as http from 'http';
import * as path from 'path';

const env = (k: string, d: string) => process.env[k] ?? d;
const ORG = env('FABRIC_ORG_DIR', path.resolve(__dirname, '../../../../..', 'fabric/fabric-samples/test-network/organizations/peerOrganizations/org1.example.com'));
const MSP_ID = env('FABRIC_MSP_ID', 'Org1MSP');
const PEER = env('FABRIC_PEER_ENDPOINT', 'localhost:7051');
const PEER_ALIAS = env('FABRIC_PEER_ALIAS', 'peer0.org1.example.com');
const CHANNEL = env('FABRIC_CHANNEL', 'mychannel');
const CHAINCODE = env('FABRIC_CHAINCODE', 'ownership');
const PORT = parseInt(env('PORT', '8801'), 10);

async function firstFile(dir: string): Promise<Buffer> {
    const files = await fs.readdir(dir);
    return fs.readFile(path.join(dir, files[0]));
}

async function contract(): Promise<Contract> {
    const user = path.join(ORG, 'users', 'User1@org1.example.com', 'msp');
    const tlsRoot = await fs.readFile(path.join(ORG, 'peers', 'peer0.org1.example.com', 'tls', 'ca.crt'));
    const client = new grpc.Client(PEER, grpc.credentials.createSsl(tlsRoot),
        { 'grpc.ssl_target_name_override': PEER_ALIAS });
    const gw = connect({
        client,
        identity: { mspId: MSP_ID, credentials: await firstFile(path.join(user, 'signcerts')) },
        signer: signers.newPrivateKeySigner(crypto.createPrivateKey(await firstFile(path.join(user, 'keystore')))),
        hash: hash.sha256,
        evaluateOptions: () => ({ deadline: Date.now() + 5000 }),
        submitOptions: () => ({ deadline: Date.now() + 15000 }),
        commitStatusOptions: () => ({ deadline: Date.now() + 60000 }),
    });
    return gw.getNetwork(CHANNEL).getContract(CHAINCODE);
}

const td = new TextDecoder();

function body(req: http.IncomingMessage): Promise<string> {
    return new Promise((ok, fail) => {
        let b = '';
        req.on('data', (c) => (b += c));
        req.on('end', () => ok(b));
        req.on('error', fail);
    });
}

function send(res: http.ServerResponse, code: number, data: unknown) {
    res.writeHead(code, { 'content-type': 'application/json' });
    res.end(JSON.stringify(data));
}

async function main() {
    const cc = await contract();
    http.createServer(async (req, res) => {
        try {
            const url = req.url ?? '/';
            if (req.method === 'GET' && url === '/health') {
                return send(res, 200, { ok: true, channel: CHANNEL, chaincode: CHAINCODE });
            }
            if (req.method === 'GET' && url === '/keys') {
                return send(res, 200, JSON.parse(td.decode(await cc.evaluateTransaction('GetKeys'))));
            }
            if (req.method === 'POST' && url === '/keys') {
                const k = JSON.parse(await body(req));
                await cc.submitTransaction('RegisterKey', k.key_id, k.public_hex);
                return send(res, 200, { ok: true });
            }
            if (req.method === 'POST' && url === '/anchor') {
                const r = await cc.submitAsync('Anchor', { arguments: [await body(req)] });
                const status = await r.getStatus();
                if (!status.successful) {
                    return send(res, 500, { error: `commit failed: ${status.code}` });
                }
                return send(res, 200, { tx_id: r.getTransactionId() });
            }
            const m = url.match(/^\/history\/([0-9a-f]{64})$/);
            if (req.method === 'GET' && m) {
                return send(res, 200, JSON.parse(td.decode(await cc.evaluateTransaction('History', m[1]))));
            }
            send(res, 404, { error: 'not found' });
        } catch (e) {
            // Chaincode rejections (bad or missing signatures) are the caller's fault: 400.
            const msg = String((e as { details?: { message: string }[] }).details?.map((d) => d.message).join('; ') || e);
            const code = /attested|already registered|must be register|prev_owner/.test(msg) ? 409
                : /signature|unknown|hash|key/.test(msg) ? 400 : 500;
            send(res, code, { error: msg });
        }
    }).listen(PORT, () => console.log(`fabric ledger gateway on :${PORT} -> ${PEER} ${CHANNEL}/${CHAINCODE}`));
}

main().catch((e) => {
    console.error(e);
    process.exit(1);
});
