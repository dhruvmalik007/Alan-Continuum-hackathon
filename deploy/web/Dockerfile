# Qovery builds this from git. The React Native app is exported to web and
# served by nginx, with the PWA files layered on top of the Expo export.
FROM node:22-alpine AS build
WORKDIR /app

ENV CI=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --include=dev
COPY frontend/ ./

# Expo inlines EXPO_PUBLIC_* at build time. Qovery passes application
# environment variables to the Docker build; declare them here so the
# patient web can reach the API and the auth service. The dev token is a
# demo-only gate (AUTH_MODE=dev), never a Cognito credential.
ARG EXPO_PUBLIC_DEMO=0
ARG EXPO_PUBLIC_API_URL=
ARG EXPO_PUBLIC_AUTH_API_URL=
ARG EXPO_PUBLIC_AUTH_MODE=dev
ARG EXPO_PUBLIC_AUTH_DEV_TOKEN=
ENV EXPO_PUBLIC_DEMO=$EXPO_PUBLIC_DEMO \
    EXPO_PUBLIC_API_URL=$EXPO_PUBLIC_API_URL \
    EXPO_PUBLIC_AUTH_API_URL=$EXPO_PUBLIC_AUTH_API_URL \
    EXPO_PUBLIC_AUTH_MODE=$EXPO_PUBLIC_AUTH_MODE \
    EXPO_PUBLIC_AUTH_DEV_TOKEN=$EXPO_PUBLIC_AUTH_DEV_TOKEN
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
