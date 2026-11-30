import { defineConfig } from "@playwright/test";

// E2E runs against an already running app (docker compose up). It never starts a server itself.
// The microphone is Chrome's fake capture device fed with a WAV: this is SYNTHETIC speech, not human validation.
const wav = process.env.FAKE_MIC_WAV ?? "";
export default defineConfig({
  testDir: "tests/e2e",
  timeout: 180_000,
  retries: 0,
  workers: 1, // the app runs on a small CPU: parallel browsers starve the language model and make timing tests flaky
  use: {
    baseURL: process.env.BASE_URL ?? "http://localhost:8000",
    channel: process.env.PW_CHANNEL ?? "chrome",
    permissions: ["microphone"],
    launchOptions: {
      args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", ...(wav ? [`--use-file-for-fake-audio-capture=${wav}`] : [])],
    },
  },
});
