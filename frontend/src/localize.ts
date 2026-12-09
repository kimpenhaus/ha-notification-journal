import languages from "translations:all";

import en from "./translations/en.json";

type Key = keyof typeof en;

export type Localize = (key: Key, values?: Record<string, string | number>) => string;

/**
 * The texts in a language, `de-CH` falling back to `de`; a text missing in it, as in a translation in progress, is
 * shown in English; one the panel does not know, as a status a newer version sends to a panel still open, as its key.
 */
export function localizer(language: string): Localize {
  const strings: Partial<Record<Key, string>> = languages[language] ?? languages[language.split("-")[0]] ?? en;
  return (key, values) =>
    (strings[key] || en[key] || key).replace(/\{(\w+)\}/g, (match, name: string) =>
      values && name in values ? String(values[name]) : match,
    );
}

export function countText(localize: Localize, count: number, one: Key, many: Key): string {
  return count === 1 ? localize(one) : localize(many, { count });
}
