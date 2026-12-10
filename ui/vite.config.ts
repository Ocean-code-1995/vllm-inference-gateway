import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  base: "/console/",
  plugins: [react()],
  server: {
    proxy: {
      "/v1/": "http://127.0.0.1:8000",
      "/gateway/v1/": "http://127.0.0.1:8000",
    },
  },
});
