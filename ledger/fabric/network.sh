#!/usr/bin/env bash
# Bring up the Fabric test network and deploy the OwnershipLedger chaincode (PRD section 7).
#
# Prerequisite (one time, ~2-3 GB): fabric-samples, binaries and images from Hyperledger's installer,
# placed next to this repository:
#   mkdir -p ../fabric && cd ../fabric
#   curl -sSLO https://raw.githubusercontent.com/hyperledger/fabric/main/scripts/install-fabric.sh
#   bash install-fabric.sh --fabric-version 2.5.10 --ca-version 1.5.13 docker samples binary
#
# Usage: ledger/fabric/network.sh up|down
# If this repository's path contains spaces, point FABRIC_SAMPLES at a space-free path (a symlink
# works): the test-network scripts do not quote their paths.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TN="${FABRIC_SAMPLES:-$HERE/../../../fabric/fabric-samples}/test-network"
case "${1:-up}" in
  up)
    (cd "$HERE/chaincode" && npm ci --no-audit --no-fund && npm run build)
    cd "$TN"
    # cryptogen (no -ca): containers only read the crypto material, so read-only VM mounts work.
    ./network.sh up createChannel -c mychannel
    # Both orgs must endorse every transaction; the chaincode additionally checks tenant signatures.
    # Fabric's scripts break on spaces in paths: deploy from a copy under the samples folder.
    CC="$TN/../ownership-chaincode"
    rm -rf "$CC" && mkdir -p "$CC" && (cd "$HERE/chaincode" && tar cf - --exclude node_modules --exclude dist .) | (cd "$CC" && tar xf -)
    # Chaincode as a service: no Docker socket inside the peers (rootless Docker, Lima, Kubernetes).
    ./network.sh deployCCAAS -c mychannel -ccn ownership -ccp "$CC" \
      -ccep "AND('Org1MSP.peer','Org2MSP.peer')"
    (cd "$HERE/gateway" && npm ci --no-audit --no-fund && npm run build)
    echo "network ready; start the bridge with: (cd $HERE/gateway && npm start)"
    ;;
  down)
    cd "$TN" && ./network.sh down
    ;;
  *) echo "usage: $0 up|down" >&2; exit 2 ;;
esac
