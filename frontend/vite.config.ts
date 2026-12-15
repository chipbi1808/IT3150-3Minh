import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
// Same-origin API proxy; credentials never enter the Vite environment.
// https://vite.dev/config/server-options#server-proxy
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: "http://127.0.0.1:8080", changeOrigin: false } },
  },
});
