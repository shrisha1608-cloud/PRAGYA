import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const apiBase = (process.env.VITE_API_BASE_URL || env.VITE_API_BASE_URL || '').trim()

  if (command === 'build' && mode === 'production' && process.env.PRAGYA_ALLOW_LOCAL_BUILD !== '1') {
    if (!apiBase) {
      throw new Error(
        'Production build aborted: VITE_API_BASE_URL must be set to your deployed HTTPS API origin (e.g. https://api.pragya.example.com).'
      )
    }
    if (/^https?:\/\/(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?(\/|$)/i.test(apiBase)) {
      throw new Error(
        `Production build aborted: VITE_API_BASE_URL cannot point to localhost (${apiBase}).`
      )
    }
  }

  return {
    plugins: [react()],
    server: { port: 5173 },
  }
})
