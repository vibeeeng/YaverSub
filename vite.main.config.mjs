import { defineConfig } from "vite";

export default defineConfig({
  build: {
    commonjsOptions: {
      include: [/desktop[\\/]main[\\/]groq-key-store\.js$/, /node_modules/]
    },
    rollupOptions: {
      external: ["electron"]
    }
  }
});
