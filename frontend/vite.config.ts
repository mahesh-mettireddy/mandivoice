import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5173, strictPort: true, proxy: { "/api": {target: "http://127.0.0.1:8010", changeOrigin: false, ws: true} } },
  build: {
    outDir: "dist",
    sourcemap: false,
    assetsInlineLimit: (file) => (file.endsWith(".woff2") ? false : undefined),
  },
});
