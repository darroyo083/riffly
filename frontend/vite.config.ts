import { defineConfig } from 'vite';
import { viteStaticCopy } from 'vite-plugin-static-copy';

export default defineConfig({
  plugins: [viteStaticCopy({ targets: [
    { src: 'node_modules/@coderline/alphatab/dist/font/Bravura*', dest: 'alphatab/font', rename: { stripBase: true } },
    { src: 'node_modules/@coderline/alphatab/LICENSE', dest: 'alphatab', rename: { stripBase: true } },
  ] })],
  server: {
    host: '127.0.0.1',
    proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true } },
  },
});
