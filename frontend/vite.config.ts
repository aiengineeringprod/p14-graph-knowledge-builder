import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API target is configurable so the same config serves Compose (api:8000) and local runs (127.0.0.1:8214).
const target = process.env.P14_API_TARGET ?? "http://127.0.0.1:8214";
const proxy = Object.fromEntries(
  ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map((path) => [path, target]),
);

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
});
