# Qovery builds this from git. The React Native app is exported to web and
# served by nginx, with the PWA files layered on top of the Expo export.
FROM node:22-alpine AS build
WORKDIR /app

ENV CI=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --include=dev
COPY frontend/ ./

# Demo mode keeps the deployed onboarding usable until the BE-00 endpoints
# are live. Rebuild with EXPO_PUBLIC_API_URL when the API contract is ready.
ENV EXPO_PUBLIC_DEMO=1
ENV EXPO_PUBLIC_API_URL=
RUN npx expo export --platform web
COPY deploy/web/inject-pwa.mjs ./
RUN node inject-pwa.mjs dist/index.html

FROM nginx:1.27-alpine
RUN rm -f /etc/nginx/conf.d/default.conf
COPY deploy/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY deploy/web/public/ /usr/share/nginx/html/

EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -qO- http://127.0.0.1/healthz || exit 1
