import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  // ls-i18n is a file: symlink; its peer imports must resolve from this app.
  resolve: {
    dedupe: [
      "react",
      "react-dom",
      "i18next",
      "react-i18next",
      "i18next-browser-languagedetector",
    ],
  },
  // Relative asset URLs: the stylesheet references the self-hosted font files
  // sitting next to it, and Django may serve them from any STATIC_URL prefix.
  base: "./",
  // Nothing is served from a public/ dir; without this a future public/ would
  // be copied into the JS output dir Django serves.
  publicDir: false,
  server: {
    port: 3004,
    proxy: {
      "/api": "http://localhost:8000",
      // The shared app bar stylesheet and the logos come from Django.
      "/static/league_manager": "http://localhost:8000",
    },
  },
  build: {
    outDir: "static/scorecard_v2/js",
    emptyOutDir: true,
    // With the default split, Vite only extracts CSS for es/cjs output; an
    // IIFE build would inject a <style> tag from JS and inline absolute font
    // URLs. Django serves the stylesheet from STATIC_URL instead, so emit one
    // bundle next to the JS entry.
    cssCodeSplit: false,
    rollupOptions: {
      input: "src/main.tsx",
      output: {
        // The Django template loads the bundle with a classic <script> tag (no
        // type="module"), so it must be IIFE. The default `es` format lets the
        // bundler emit `import.meta` (e.g. from deps), which throws "Cannot
        // use 'import.meta' outside a module" in a classic script and stops
        // the app from mounting. With one entry and no dynamic imports, IIFE
        // is also what keeps the output a single scorecard_v2.js file.
        format: "iife",
        entryFileNames: "scorecard_v2.js",
        // Fonts keep their descriptive names; the stylesheet gets the stable
        // name the Django template links.
        assetFileNames: (assetInfo) => {
          const name = assetInfo.names[0] ?? "";
          return name.endsWith(".css")
            ? "scorecard_v2.css"
            : "scorecard_v2-[name][extname]";
        },
      },
    },
  },
});
