import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

// The API is reached through the same origin, so no CORS setup is needed.
const api = process.env.API_URL ?? "http://localhost:5080";

export default defineConfig({
  plugins: [vue()],
  server: { port: 5173, proxy: { "/api": api } },
  preview: { port: 5173, proxy: { "/api": api } },
});
