/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Builds src/main.ts and its stylesheet into ../static/app/ (served by Flask at /static/app/).
// The entry files keep fixed names (app.js, app.css) so templates can link them; later chunks and fonts get a
// hash in their names. emptyOutDir clears static/app/ only: static/charts and static/vendor are never touched.
//
// The CSS is written as authored: Tailwind's optimizer and Vite's CSS minifier (both Lightning CSS) are off. They
// rewrote rules, e.g. "background: transparent" into "background: 0 0" (a different background-position) and
// "max-width: 640px" into "width<=640px" (ignored before Chrome 104 / Safari 16.4). Cost: about 17 kB more
// (about 11 kB gzipped). The utilities of the header control come out flat (hover inside "@media (hover: hover)",
// data-[...] variants as attribute selectors; read in the built file). A later utility could be written nested
// (e.g. "@supports" inside a rule), which would need CSS nesting (Chrome 120, Safari 17.2, Firefox 117).
export default defineConfig({
  base: '/static/app/',
  plugins: [react(), tailwindcss({ optimize: false })],  // react(): the .tsx files of the islands
  build: {
    outDir: '../static/app',
    emptyOutDir: true,
    cssMinify: false,
    manifest: false,
    sourcemap: false,
    assetsInlineLimit: 0,
    rolldownOptions: {
      input: { app: 'src/main.ts' },
      output: {
        entryFileNames: '[name].js',
        chunkFileNames: 'chunks/[name]-[hash].js',
        assetFileNames: (info) =>
          (info.names ?? []).some((name) => name.endsWith('.css')) ? '[name][extname]' : 'assets/[name]-[hash][extname]',
      },
    },
  },
  // "npx vitest run": the tests beside the source, each in a jsdom page (no browser is started).
  // css: true lets a test read a stylesheet as text ("tokens.css?raw"); without it vitest hands tests an empty file.
  test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'], css: true },
  // Only the tests use a server. One of them reads the built ../static/app/theme-init.js as text; that file lies
  // outside this folder, and without this line vitest refuses it ("Denied ID") whenever the built file has
  // changed while the test file is still in vitest's cache. Only this folder and the built files are allowed,
  // not the rest of the repository. The build does not read this setting.
  server: { fs: { allow: ['.', '../static/app'] } },
})
