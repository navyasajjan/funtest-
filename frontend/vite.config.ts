import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The API runs on :8000; the dev server forwards to it, so the browser talks to one origin.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
    },
  },
  test: { environment: "node" },
});
