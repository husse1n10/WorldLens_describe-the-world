import { defineConfig } from 'vite';
import react from "@vitejs/plugin-react";

export default defineConfig(({ command }) => ({
  base: command === 'build' ? '/static/admin-dashboard/' : '/',
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      ['/auth', '/status', '/sessions', '/history', '/analyses', '/questions', '/admin/emergency-alerts'].map((path) => [
        path, 'http://127.0.0.1:8000',
      ]),
    ),
  },
}));
