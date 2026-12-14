# TMF633 Service Catalog (ODA component TMFC006)
#
# Bun is used for both dependency install and runtime, so development and the
# container use the same tool. `--frozen-lockfile` makes the build reproducible;
# the lockfile is committed alongside this Dockerfile.

FROM oven/bun:1.4.5-slim AS deps
WORKDIR /app
COPY package.json bun.lock* ./
RUN bun install --frozen-lockfile --production

FROM oven/bun:1.4.5-slim
WORKDIR /app

# Run unprivileged. The bun image ships a `bun` user (uid 1000).
COPY --from=deps --chown=bun:bun /app/node_modules ./node_modules
COPY --chown=bun:bun package.json ./
COPY --chown=bun:bun src ./src
COPY --chown=bun:bun schema.sql ./

USER bun
ENV NODE_ENV=production \
    PORT=8080

EXPOSE 8080

# The image is immutable; configuration arrives as environment variables
# (PGHOST, PGUSER, ...) from the component's Helm chart.
CMD ["bun", "run", "src/server.js"]
