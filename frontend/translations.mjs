import { readdir } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const ID = "translations:all";
const TRANSLATIONS = fileURLToPath(new URL("src/translations/", import.meta.url));

/** Every `src/translations/<language>.json` by its language code, as the module `translations:all`, so a new language
 * needs no code. */
async function translationsModule() {
  const languages = (await readdir(TRANSLATIONS)).filter((file) => file.endsWith(".json")).sort();
  const imports = languages.map((file, index) => `import t${index} from ${JSON.stringify(TRANSLATIONS + file)};`);
  const entries = languages.map((file, index) => `${JSON.stringify(file.slice(0, -5))}: t${index}`);
  return `${imports.join("\n")}\nexport default { ${entries.join(", ")} };`;
}

export const esbuildTranslations = {
  name: "translations",
  setup(build) {
    build.onResolve({ filter: /^translations:all$/ }, () => ({ path: "all", namespace: "translations" }));
    build.onLoad({ filter: /.*/, namespace: "translations" }, async () => ({
      contents: await translationsModule(),
      resolveDir: TRANSLATIONS,
      loader: "js",
      watchDirs: [TRANSLATIONS],
    }));
  },
};

export const viteTranslations = {
  name: "translations",
  resolveId: (id) => (id === ID ? `\0${ID}` : undefined),
  load: (id) => (id === `\0${ID}` ? translationsModule() : undefined),
};
