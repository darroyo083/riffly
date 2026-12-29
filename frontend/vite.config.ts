import { defineConfig, type Plugin } from 'vite';
import { viteStaticCopy } from 'vite-plugin-static-copy';

// alphaTab 1.9 has no display switch for duration ties on a tab-only staff.
// Skip only their two drawing glyphs. Keep the notes, bends, taps and effect slurs.
const hideDurationTies: Plugin = {
  name: 'riffly-hide-duration-ties',
  enforce: 'pre',
  transform(code, id) {
    if (!id.split('?')[0].endsWith('/alphaTab.core.mjs')) return;
    const origin = 'if (n.isTieOrigin && renderer.showTiedNotes && n.tieDestination.isVisible)';
    const destination = 'if (n.isTieDestination && renderer.showTiedNotes)';
    for (const condition of [origin, destination]) {
      if (code.split(condition).length !== 2) {
        this.error('Revisar el dibujo de ligaduras tras actualizar alphaTab.');
      }
      code = code.replace(condition, 'if (false)');
    }
    return { code, map: null };
  },
};

export default defineConfig({
  optimizeDeps: { exclude: ['@coderline/alphatab'] },
  plugins: [hideDurationTies, viteStaticCopy({ targets: [
    { src: 'node_modules/@coderline/alphatab/dist/font/Bravura*', dest: 'alphatab/font', rename: { stripBase: true } },
    { src: 'node_modules/@coderline/alphatab/LICENSE', dest: 'alphatab', rename: { stripBase: true } },
  ] })],
  server: {
    host: '127.0.0.1',
    proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true } },
  },
});
