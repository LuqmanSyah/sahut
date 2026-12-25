import { reactRouter } from "@react-router/dev/vite";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

const API = "http://localhost:8000";

export default defineConfig({
  plugins: [tailwindcss(), reactRouter()],
  resolve: { tsconfigPaths: true },
  // Dashboard dan API harus tampak satu domain, karena cookie sesinya
  // SameSite=Strict. Di server, bagian ini dikerjakan Caddy.
  server: {
    port: 5175,
    strictPort: true,
    proxy: { "/api": API, "/ws": { target: API, ws: true } },
  },
});
