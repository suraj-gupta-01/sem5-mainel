/// <reference types="vitest/config" />
import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@results": fileURLToPath(new URL("../results", import.meta.url)),
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  // the Evaluation screen imports the committed study results from ../results at build time
  server: { port: 5173, fs: { allow: [".."] } },
  build: {
    rollupOptions: {
      output: {
        // React and everything that only React needs in one chunk, the other packages in another.
        // A per-package map split React across two chunks that imported each other (blank page in production).
        manualChunks(id: string) {
          if (!id.includes("node_modules")) return undefined;
          return /node_modules\/(react|react-dom|react-router|react-router-dom|@remix-run|scheduler|use-sync-external-store)\//.test(id) ? "react" : "vendor";
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./tests/setup.ts"],
    css: false,
  },
});
