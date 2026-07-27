import path from "node:path";
import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const backendTarget = process.env.YAVERSUB_BACKEND_URL || "http://127.0.0.1:8000";

export default defineConfig({
  root: path.join(__dirname, "desktop", "renderer"),
  base: "/desktop/",
  plugins: [react()],
  server: {
    proxy: {
      "/health": {
        target: backendTarget,
        changeOrigin: true
      },
      "/jobs": {
        target: backendTarget,
        changeOrigin: true
      },
      "/downloads": {
        target: backendTarget,
        changeOrigin: true
      }
    }
  },
  build: {
    outDir: path.join(__dirname, "app", "static", "desktop"),
    emptyOutDir: true
  }
});
