import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

// The API is reached through the same origin, so no CORS setup is needed.
const api = process.env.API_URL ?? "http://localhost:5080";
const chat = process.env.CHAT_URL ?? "http://localhost:8000";
const proxy = { "/api/chat": chat, "/api": api };

export default defineConfig({
  plugins: [vue()],
  server: { port: 5173, proxy },
  preview: { port: 5173, proxy },
});
