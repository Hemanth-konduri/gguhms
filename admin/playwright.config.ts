import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:5187",
    channel: "chrome",
    viewport: { width: 1440, height: 900 },
  },
  webServer: [
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5187 --strictPort",
      url: "http://127.0.0.1:5187",
      env: {
        VITE_API_URL: "http://127.0.0.1:8107/api/v1",
        VITE_GOOGLE_MAPS_KEY: "",
      },
    },
    {
      command: "python -m tests.browser_server",
      cwd: "../backend",
      url: "http://127.0.0.1:8107/health",
    },
  ],
});
