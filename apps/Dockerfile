FROM oven/bun:1.4.2-slim AS build
WORKDIR /apps
COPY dashboard/package.json dashboard/bun.lock dashboard/
RUN cd dashboard && bun install --frozen-lockfile
COPY widget/package.json widget/bun.lock widget/
RUN cd widget && bun install --frozen-lockfile
COPY . .
RUN cd dashboard && bun run build
# Halaman toko demo memuat widget dari alamat Sahut, seperti di toko sungguhan.
ARG SAHUT_URL=http://localhost:8080
RUN cd widget && bun run build \
    && sed -i "s#\"/widget.js\" data-api-url=\"[^\"]*\"#\"$SAHUT_URL/widget.js\"#" dist/index.html \
    && grep -q "\"$SAHUT_URL/widget.js\"" dist/index.html

FROM caddy:2.11.9-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /apps/dashboard/build/client /srv/dashboard
COPY --from=build /apps/widget/dist/widget.js /srv/dashboard/
COPY --from=build /apps/widget/dist /srv/store
