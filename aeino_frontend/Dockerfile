# syntax=docker/dockerfile:1

# ── Deps: install with npm cache ─────────────────────────────────────
FROM node:22-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json* ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci --prefer-offline --legacy-peer-deps

# ── Build: compile TypeScript + Vite ─────────────────────────────────
FROM node:22-alpine AS build
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
# VITE_* values are baked into the bundle, so they arrive as build args only
# (DEP-IMG-08) — .env is excluded by .dockerignore. Every value ends up public
# in the browser: never pass a secret as a VITE_* arg.
# Production always routes through the nginx proxy, hence the /api default.
ARG VITE_API_BASE_URL=/api
ARG VITE_NESHAN_API_KEY
# Delete any .env that slipped past .dockerignore, then write the args to
# .env.production.local, the file Vite reads with the highest priority.
RUN rm -f .env .env.*     && printf 'VITE_API_BASE_URL=%s
VITE_NESHAN_API_KEY=%s
' "$VITE_API_BASE_URL" "$VITE_NESHAN_API_KEY" > .env.production.local
RUN npx vite build

# ── Runtime: unprivileged nginx serving static files only ────────────
FROM nginx:1.27-alpine AS runtime
# nginx config is volume-mounted at runtime (see docker-compose.yml). The image
# runs as the nginx user on 8080, so compose adds no capability (DEP-IMG-02).
RUN rm -rf /usr/share/nginx/html/* /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
RUN chown -R nginx:nginx /usr/share/nginx/html /var/cache/nginx /var/log/nginx /etc/nginx/conf.d     && touch /var/run/nginx.pid     && chown nginx:nginx /var/run/nginx.pid
USER nginx
EXPOSE 8080
# HEALTHCHECK is defined in docker-compose.yml (not here) — keeps the probe
# logic in one place and lets compose redeploy the check without rebuilding.
