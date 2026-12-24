# Sajt. Adrese i kontakt se citaju pri pokretanju, pa je ista slika dobra za svaki domen.
FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web ./
# `next start` cita next.config.ts, a za to mu treba TypeScript. Bez njega bi ga skidao sa interneta pri
# svakom pokretanju, pa ostaje ovaj iz package-lock.json.
RUN npm run build && mv node_modules/typescript /typescript \
    && npm prune --omit=dev --no-audit --no-fund && mv /typescript node_modules/typescript \
    && rm -rf .next/cache

FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 \
    REQUIRED_ENV="API_BASE_URL" DECLARED_ENV="SITE_URL CONTACT_EMAIL"
# Sajtu ne trebaju, a nose svoje pakete sa poznatim ranjivostima i umeju da instaliraju nove.
RUN rm -rf /usr/local/lib/node_modules /opt/yarn* /usr/local/bin/npm /usr/local/bin/npx \
    /usr/local/bin/yarn /usr/local/bin/yarnpkg /usr/local/bin/corepack
COPY docker/server/require-env.sh /require-env.sh
COPY --from=build /app/package.json /app/next.config.ts /app/tsconfig.json ./
COPY --from=build /app/lib ./lib
COPY --from=build /app/public ./public
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/.next ./.next
USER 10001:10001
EXPOSE 3000
ENTRYPOINT ["sh", "/require-env.sh"]
CMD ["node", "node_modules/next/dist/bin/next", "start", "-H", "0.0.0.0", "-p", "3000"]
# robots.txt ne zavisi od API-ja: kad API padne, sajt je i dalje ziv i to sam kaze posetiocu.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:3000/robots.txt').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))"]
