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
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TN="${FABRIC_SAMPLES:-$HERE/../../../fabric/fabric-samples}/test-network"
case "${1:-up}" in
  up)
    (cd "$HERE/chaincode" && npm ci --no-audit --no-fund && npm run build)
    cd "$TN"
    ./network.sh up createChannel -c mychannel -ca
    # Both orgs must endorse every transaction; the chaincode additionally checks tenant signatures.
    ./network.sh deployCC -c mychannel -ccn ownership -ccp "$HERE/chaincode" -ccl typescript \
      -ccep "AND('Org1MSP.peer','Org2MSP.peer')"
    (cd "$HERE/gateway" && npm ci --no-audit --no-fund && npm run build)
    echo "network ready; start the bridge with: (cd $HERE/gateway && npm start)"
    ;;
  down)
    cd "$TN" && ./network.sh down
    ;;
  *) echo "usage: $0 up|down" >&2; exit 2 ;;
esac
