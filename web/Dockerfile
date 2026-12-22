# TransitIQ web (Phase 9, D-034): Next.js standalone server. Build context: web/
FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:22-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
# app icons, the service worker and the offline page (the installable app, D-035)
COPY --from=build /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
