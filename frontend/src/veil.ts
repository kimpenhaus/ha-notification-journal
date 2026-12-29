import type { TemplateResult } from "lit";

/** Stands for a hidden text; the server masks it so (`MASK` in `hidden.py`). */
export const MASK = "••••";
/** A hidden text, masked or, in a revealed record, as it is between the marks the server puts around it. */
const HIDDEN = new RegExp(`${MASK}|\uE000([^\uE000\uE001]*)\uE001`, "g");
/**
 * Starts what stands for a hidden text in a text that is taken apart first, before its place among them. Random, or a
 * text from outside could name a secret beside it and get it into the address of a picture.
 */
const START = `\uE000${crypto.getRandomValues(new Uint32Array(2)).join("x")}x`;
const PLACE = new RegExp(`${START}(\\d+)\uE001`, "g");

/** Draws a hidden text, given as it shows. */
export type Field = (text: string) => TemplateResult;
type Part = string | TemplateResult;
/** A text as it is drawn, with its hidden ones as fields. */
export type Drawn = Part | Part[];

/** The hidden texts taken out of a text before it is parsed, to put them back as they are where they are shown. */
export interface Hidden {
  /** The text with a placeholder, a letter to any parser, for each hidden one. */
  source: string;
  /** A piece of the text with its hidden ones drawn. */
  draw: (text: string) => Drawn;
  /** Only the hidden ones in a piece of the text, for an address that is not shown itself. */
  fields: (text: string) => TemplateResult[];
  /** A piece of the text with its hidden ones as they show, for an address. */
  write: (text: string) => string;
}

function split(text: string, hidden: RegExp, draw: (match: RegExpMatchArray) => Part): Drawn {
  const parts: Part[] = [];
  let last = 0;
  for (const match of text.matchAll(hidden)) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    parts.push(draw(match));
    last = match.index + match[0].length;
  }
  if (!parts.length) return text;
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

/** A text with its hidden ones drawn as fields. */
export function veil(text: string, field: Field): Drawn {
  return split(text, HIDDEN, (match) => field(match[1] ?? match[0]));
}

export function takeOut(text: string, field: Field | undefined): Hidden {
  if (!field) return { source: text, draw: (piece) => piece, fields: () => [], write: (piece) => piece };
  const found: string[] = [];
  const drawn = (match: RegExpMatchArray): TemplateResult => field(found[Number(match[1])]!);
  return {
    source: text.replace(HIDDEN, (match, shown?: string) => `${START}${found.push(shown ?? match) - 1}\uE001`),
    draw: (piece) => split(piece, PLACE, drawn),
    fields: (piece) => [...piece.matchAll(PLACE)].map(drawn),
    write: (piece) => piece.replace(PLACE, (_, place) => found[Number(place)]!),
  };
}

/** A revealed value without the marks of its hidden texts, at any depth. */
export function unmarked<T>(value: T): T {
  if (typeof value === "string") return value.replace(/\uE000([^\uE000\uE001]*)\uE001/g, "$1") as T;
  if (Array.isArray(value)) return value.map(unmarked) as T;
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, unmarked(item)])) as T;
}
