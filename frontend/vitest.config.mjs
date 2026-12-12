import { defineConfig } from "vitest/config";

import { viteTranslations } from "./translations.mjs";

export default defineConfig({
  plugins: [viteTranslations],
  test: {
    environment: "happy-dom",
    include: ["test/**/*.test.ts"],
    restoreMocks: true,
    coverage: {
      provider: "v8",
      include: ["src/**/*.ts"],
      exclude: ["src/**/*.d.ts", "src/types.ts"],
      reporter: ["text", ["text", { file: "coverage.txt" }], "html"],
      reportOnFailure: true,
    },
  },
});
