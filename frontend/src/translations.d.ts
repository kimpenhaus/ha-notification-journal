/** Every file in `src/translations/`, by its language code; `build.mjs` gathers them. */
declare module "translations:all" {
  const languages: Record<string, Record<string, string>>;
  export default languages;
}
