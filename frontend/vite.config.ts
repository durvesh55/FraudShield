import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

const api = process.env.FS_API_URL ?? "http://127.0.0.1:8020";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy: { "/api": api } },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true, proxy: { "/api": api } },
  build: {
    rollupOptions: { output: { manualChunks: { charts: ["recharts"], react: ["react", "react-dom", "react-router"] } } },
  },
  test: { include: ["src/**/*.test.ts"] },
});
