/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In Docker (compose.override.yaml) the API lives in the "backend" container, and file
// changes made on a Windows host only reach the container if the watcher polls.
// 127.0.0.1, not localhost: uvicorn listens on IPv4 only, so skip a doomed IPv6 attempt.
const apiTarget = process.env.API_PROXY_TARGET ?? "http://127.0.0.1:8000";
const usePolling = process.env.WATCH_POLLING === "true";

export default defineConfig({
  plugins: [react()],
  // Read VITE_* settings (the Esri key) from the repository's shared .env. Only VITE_-prefixed
  // variables ever reach the browser, so the database password stays server-side.
  envDir: "..",
  build: {
    // MapLibre is one ~1.1 MB chunk (~300 kB gzipped). It is loaded lazily, after the page shell.
    chunkSizeWarningLimit: 1200,
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: apiTarget, changeOrigin: true },
    },
    watch: usePolling ? { usePolling: true, interval: 300 } : undefined,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/setupTests.ts"],
    restoreMocks: true,
  },
});
