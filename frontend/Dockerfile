# syntax=docker/dockerfile:1

FROM node:26-slim AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci

# Development: Vite dev server. compose.override.yaml bind-mounts the source and keeps the
# container's own node_modules (Linux binaries) in a volume.
FROM deps AS dev
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]

FROM deps AS build
# Public by nature (it travels with every tile request); restrict it by referrer in ArcGIS.
ARG VITE_ESRI_API_KEY=""
ENV VITE_ESRI_API_KEY=$VITE_ESRI_API_KEY
COPY . .
RUN npm run build

# Production: Caddy serves the built SPA and proxies /api to the backend.
FROM caddy:2-alpine AS prod
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
