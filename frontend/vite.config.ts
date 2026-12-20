import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

const apiUrl = process.env.VITE_API_BASE_URL || 'http://localhost:8000'
const livekitUrl = process.env.VITE_LIVEKIT_URL || 'ws://localhost:7880'
const livekitHttpUrl = livekitUrl.replace(/^ws(s?):/, 'http$1:')

// @vitejs/plugin-react injects an inline Refresh preamble only during `vite dev`.
const viteDevPreambleHash = "'sha256-Z2/iFzh9VMlVkEOar1f/oSHWwQk3ve1qk/C2WdsC4Xk='"

function buildCsp(scriptSrc: string, isDev: boolean): string {
  const devConnectSources = isDev
    ? ' http://127.0.0.1:8000 ws://127.0.0.1:7880 http://127.0.0.1:7880'
    : ''
  return [
    "default-src 'self'",
    `script-src ${scriptSrc}`,
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data:",
    `connect-src 'self' ${apiUrl} ${livekitUrl} ${livekitHttpUrl}${devConnectSources}`,
    "object-src 'none'",
    "base-uri 'self'",
    "frame-ancestors 'none'",
  ].join('; ')
}

const baseSecurityHeaders = {
  'X-Content-Type-Options': 'nosniff',
  'Referrer-Policy': 'no-referrer',
  'X-Frame-Options': 'DENY',
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    headers: {
      ...baseSecurityHeaders,
      'Content-Security-Policy': buildCsp(`'self' ${viteDevPreambleHash}`, true),
    },
  },
  preview: {
    headers: {
      ...baseSecurityHeaders,
      'Content-Security-Policy': buildCsp("'self'", false),
    },
  },
})
