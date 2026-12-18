import { defineConfig } from 'vite'

// The second, tiny build: src/theme-init.ts as ONE classic script, static/app/theme-init.js. It must run in
// <head> before the first paint, so it cannot be a module (modules are deferred): the format is an IIFE with a
// fixed name, no hash and no import. It runs after the main build and must not empty the folder that build wrote.
export default defineConfig({
  build: {
    outDir: '../static/app',
    emptyOutDir: false,
    copyPublicDir: false,
    target: 'es2017',
    lib: { entry: 'src/theme-init.ts', formats: ['iife'], name: 'ugsThemeInit', fileName: () => 'theme-init.js' },
  },
})
