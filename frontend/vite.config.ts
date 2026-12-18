import { defineConfig } from 'vite'
import tailwindcss from '@tailwindcss/vite'

// Builds src/main.ts and its stylesheet into ../static/app/ (served by Flask at /static/app/).
// The entry files keep fixed names (app.js, app.css) so templates can link them; later chunks and fonts get a
// hash in their names. emptyOutDir clears static/app/ only: static/charts and static/vendor are never touched.
//
// The CSS is written as authored: Tailwind's optimizer and Vite's CSS minifier (both Lightning CSS) are off. They
// rewrote rules, e.g. "background: transparent" into "background: 0 0" (a different background-position) and
// "max-width: 640px" into "width<=640px" (ignored before Chrome 104 / Safari 16.4). Cost: about 17 kB more
// (about 11 kB gzipped). Note for later increments: Tailwind utilities with variants are then left nested
// (e.g. "@supports" inside a rule), which needs CSS nesting (Chrome 120, Safari 17.2, Firefox 117).
export default defineConfig({
  base: '/static/app/',
  plugins: [tailwindcss({ optimize: false })],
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
})
