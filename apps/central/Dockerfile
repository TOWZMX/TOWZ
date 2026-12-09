# Builds the Vite app and serves it as static files. Railway: set this service's root directory to apps/<app>.
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Variables set on the Railway service named VITE_* are baked into the build. Declare each one here.
ARG VITE_API_URL
ENV VITE_API_URL=$VITE_API_URL
# Dirección pública de la app Cliente: de aquí sale el enlace de rastreo que Central comparte
ARG VITE_CLIENTE_URL
ENV VITE_CLIENTE_URL=$VITE_CLIENTE_URL
RUN npm run build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
