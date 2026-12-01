/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

// En desarrollo, /api se reenvía a la API (make api, puerto 8000). En Docker lo
// hace nginx (frontend/nginx.conf). El front nunca habla directo con otro origen.
const API = process.env.API_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: "autoUpdate",
      injectRegister: "auto",
      includeAssets: ["icono.svg"],
      manifest: {
        name: "Copiloto ERP — demo",
        short_name: "Copiloto ERP",
        description: "Copiloto conversacional sobre un ERP simulado (datos sintéticos).",
        lang: "es-MX",
        theme_color: "#1d3557",
        background_color: "#f6f7f9",
        display: "standalone",
        start_url: "/inicio",
        icons: [
          { src: "/icono-192.png", sizes: "192x192", type: "image/png" },
          { src: "/icono-512.png", sizes: "512x512", type: "image/png" },
          { src: "/icono-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        // Solo se guarda la aplicación. Los datos del ERP y del chat nunca se
        // guardan en caché: siempre van a la red con la sesión del usuario.
        globPatterns: ["**/*.{js,css,html,svg,png,woff2}"],
        navigateFallback: "/index.html",
        navigateFallbackDenylist: [/^\/api\//],
        runtimeCaching: [],
      },
    }),
  ],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: API, changeOrigin: true, rewrite: (p) => p.replace(/^\/api/, "") },
    },
  },
  build: {
    chunkSizeWarningLimit: 1200,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
