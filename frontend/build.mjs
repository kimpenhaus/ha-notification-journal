import { readdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";

import { build } from "esbuild";

const TRANSLATIONS = fileURLToPath(new URL("src/translations/", import.meta.url));

/** Bundles every `src/translations/<language>.json` as `translations:all`, so a new language needs no code. */
const translations = {
  name: "translations",
  setup(build) {
    build.onResolve({ filter: /^translations:all$/ }, () => ({ path: "all", namespace: "translations" }));
    build.onLoad({ filter: /.*/, namespace: "translations" }, async () => {
      const languages = (await readdir(TRANSLATIONS)).filter((file) => file.endsWith(".json")).sort();
      const imports = languages.map((file, index) => `import t${index} from ${JSON.stringify(`./${file}`)};`);
      const entries = languages.map((file, index) => `${JSON.stringify(file.slice(0, -5))}: t${index}`);
      return {
        contents: `${imports.join("\n")}\nexport default { ${entries.join(", ")} };`,
        resolveDir: TRANSLATIONS,
        loader: "js",
        watchDirs: [TRANSLATIONS],
      };
    });
  },
};

await build({
  entryPoints: { panel: "src/panel.ts", iconset: "src/iconset.ts" },
  outdir: "../custom_components/notification_journal/frontend",
  bundle: true,
  format: "esm",
  target: "es2022",
  minify: true,
  legalComments: "none",
  logLevel: "info",
  plugins: [translations],
});
