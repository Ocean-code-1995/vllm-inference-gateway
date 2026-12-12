import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ command, mode }) => {
  const config = { base: "/console/", plugins: [react()] };
  if (command === "build") return config;

  const env = loadEnv(mode, "..", "GATEWAY_PORT");
  const port = Number(env.GATEWAY_PORT || 8000);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error("GATEWAY_PORT must be an integer from 1 to 65535.");
  }
  const gateway = `http://127.0.0.1:${port}`;
  return {
    ...config,
    server: { proxy: { "/v1/": gateway, "/gateway/v1/": gateway } },
  };
});
