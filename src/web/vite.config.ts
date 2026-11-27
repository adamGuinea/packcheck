import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The repo's one .env is two folders up; only VITE_ settings reach the browser (WEB-2).
const envDir = "../..";

export default defineConfig({
  plugins: [react()],
  envDir,
  server: {
    port: 5173,
    strictPort: true,
    // /api/* goes to the local API, so the browser talks to one origin and the API needs no CORS (WEB-3).
    proxy: {
      "/api": {
        target: "http://localhost:5080",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: false,
    // Tests never use the local .env's sign-in settings: CI has none, so they'd pass locally and fail there.
    env: { VITE_ENTRA_WEB_CLIENT_ID: "", VITE_ENTRA_TENANT_ID: "", VITE_ENTRA_API_CLIENT_ID: "", VITE_API_BASE: "" },
  },
});
