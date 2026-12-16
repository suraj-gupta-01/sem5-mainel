# Chaincode as a service: peers dial this container, so they need no Docker socket (works on rootless
# Docker and Kubernetes). Built by test-network's deployCCAAS.
FROM node:20-slim AS build
WORKDIR /cc
COPY package.json package-lock.json tsconfig.json ./
RUN npm ci --no-audit --no-fund
COPY src ./src
RUN npx tsc && npm prune --omit=dev

FROM node:20-slim
ARG CC_SERVER_PORT=9999
WORKDIR /cc
COPY --from=build /cc/node_modules ./node_modules
COPY --from=build /cc/dist ./dist
COPY package.json ./
ENV NODE_ENV=production
EXPOSE ${CC_SERVER_PORT}
USER node
CMD ["sh", "-c", "exec npx fabric-chaincode-node server --chaincode-address=$CHAINCODE_SERVER_ADDRESS --chaincode-id=$CHAINCODE_ID"]
