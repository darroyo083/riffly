import { build } from 'vite';
import { copyFile, rename } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
process.chdir(fileURLToPath(new URL('.', import.meta.url)));
const outDir = '../.lab/viewer/dist';
await build({
  publicDir: false,
  build: { outDir, emptyOutDir: true, rollupOptions: { input: 'viewer.html' } },
});
await rename(outDir + '/viewer.html', outDir + '/index.html');
for (const name of ['barlow-license.txt', 'dm-license.txt', 'dither-license.txt']) {
  await copyFile('public/' + name, outDir + '/' + name);
}
