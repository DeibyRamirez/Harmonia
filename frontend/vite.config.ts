import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// En producción la UI se sirve bajo /ui/ (FastAPI StaticFiles).
// En dev (5173) se proxya la API a 127.0.0.1:8000 (API local por defecto).
const API_PATHS = [
  "/health",
  "/stats",
  "/crews",
  "/pool",
  "/schedules",
  "/agents",
  "/tasks",
  "/mcp",
  "/llm",
  "/connections",
  "/media",
  "/metrics",
  "/tools",
  "/docs",
  "/openapi.json",
];

export default defineConfig({
  base: "/ui/",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      ...Object.fromEntries(
        API_PATHS.map((p) => [p, { target: "http://127.0.0.1:8000", changeOrigin: true }])
      ),
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
  },
});
