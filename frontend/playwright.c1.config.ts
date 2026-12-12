import {defineConfig} from '@playwright/test'
export default defineConfig({
 testDir:'tests',testMatch:'c1-*.spec.ts',workers:1,timeout:45000,
 use:{baseURL:process.env.BASE_URL??'http://127.0.0.1:5173',
 launchOptions:{executablePath:process.env.CHROMIUM_PATH??'/usr/bin/chromium'}}
})
