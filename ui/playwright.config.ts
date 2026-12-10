import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  use: {
    baseURL: "http://127.0.0.1:18764",
    permissions: ["clipboard-read", "clipboard-write"],
  },
  webServer: {
    command: "node tests/server.mjs",
    url: "http://127.0.0.1:18764/console/",
    reuseExistingServer: false,
  },
});
