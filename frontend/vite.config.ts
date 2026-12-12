import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Tek kural: /api ile başlayan her istek arka uca gider. Arayüz ile API
    // tarayıcıya aynı köken göründüğü için CORS diye bir konu kalmıyor.
    // changeOrigin akış (SSE) yanıtlarının tamponlanmadan geçmesi için de
    // gerekli — aksi halde olaylar toplu hâlde düşerdi.
    proxy: {
      "/api": { target: "http://localhost:8000", changeOrigin: true },
    },
  },
});
