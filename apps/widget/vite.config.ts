import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Halaman toko demo disalin ke dist/ lewat publicDir, sehingga satu server
// statis menyajikan halaman dan widget.js seperti di toko sungguhan.
export default defineConfig({
  plugins: [react()],
  publicDir: "demo",
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    lib: {
      entry: "src/main.tsx",
      formats: ["iife"],
      name: "SahutWidget",
      fileName: () => "widget.js",
    },
  },
  preview: { port: 5173, strictPort: true },
});
