import { html, nothing, type TemplateResult } from "lit";
import { Marked, type MarkedToken, type Token, type Tokens } from "marked";

import { followInternal, isInternal, isPublic, safeUrl } from "./address";
import { type Field, type Hidden, takeOut } from "./veil";

/** Reads what Home Assistant's own notifications read: GitHub's Markdown, where a line break is one. */
const MARKDOWN = new Marked({ gfm: true, breaks: true });
/** How many lists, quotes, sections and styles are drawn inside each other; what lies deeper is shown as text. */
const DEEPEST = 20;
const SECTION_TAG = /^<(\/?)(details|summary)(?=[\s/>])([^<>]*)>$/i;
const BREAK_TAG = /^<br\s*\/?>$/i;
const STYLE_TAG = /^<(\/?)([a-z]+)(?=[\s/>])[^<>]*>$/i;
/** The formatting tags drawn as such; with sections and line breaks the only HTML that is not shown as text. */
const STYLES = new Map<string, (content: Part[]) => TemplateResult>([
  ["b", (content) => html`<b>${content}</b>`],
  ["strong", (content) => html`<strong>${content}</strong>`],
  ["i", (content) => html`<i>${content}</i>`],
  ["em", (content) => html`<em>${content}</em>`],
  ["u", (content) => html`<u>${content}</u>`],
  ["s", (content) => html`<s>${content}</s>`],
  ["sub", (content) => html`<sub>${content}</sub>`],
  ["sup", (content) => html`<sup>${content}</sup>`],
  ["code", (content) => html`<code>${content}</code>`],
]);

const ENTITY = /&(?:#\d+|#x[\da-f]+|[a-z][a-z\d]*);/gi;

/**
 * The parser leaves entities to the HTML it would write; Lit writes text. The `x` keeps those for whitespace, which a
 * browser drops at the start of a document.
 */
function decoded(text: string): string {
  return text.replace(ENTITY, (entity) =>
    new DOMParser().parseFromString(`x${entity}`, "text/html").body.textContent!.slice(1),
  );
}

type Part = TemplateResult | string | Part[];

/** The images in a text: the addresses that could not be loaded, shown as links, and what to do when one cannot. */
export interface TextImages {
  failed: ReadonlySet<string>;
  fail: (address: string) => void;
}

/** Where in the text a token is drawn. */
interface Place {
  depth: number;
  /** In a link, which holds no other one. */
  linked: boolean;
  images: TextImages;
  /** The definitions (`[name]: address`) that a link or an image uses. */
  used: ReadonlySet<string>;
  hidden: Hidden;
  /** Ends the section around the list or quote this is in. */
  end: () => void;
}

const inside = (place: Place): Place => ({ ...place, depth: place.depth + 1 });
const rawText = (tokens: Token[], { hidden }: Place): Part => hidden.draw(tokens.map((token) => token.raw).join(""));
const newTab = (label: Part, href: string): Part =>
  html`<a href=${href} target="_blank" rel="noopener noreferrer">${label}</a>`;

function link(label: Part, address: string, { linked, hidden }: Place): Part {
  const href = safeUrl(hidden.write(address));
  if (linked || !href) return label;
  if (isInternal(href)) return html`<a href=${href} @click=${followInternal}>${label}</a>`;
  return newTab(label, href);
}

/** The name of the definition a link or an image refers to, if it does not hold its address itself. */
function reference(raw: string): string | undefined {
  const name = /\[([^[\]]+)\](\[\])?$/.exec(raw)?.[1];
  return name?.toLowerCase().replace(/\s+/g, " ");
}

/** A link or an image with the hidden texts of its address beside it, unless its definition stands in the text. */
function withFields(part: Part, token: Tokens.Link | Tokens.Image, { hidden, used }: Place): Part {
  const name = reference(token.raw);
  if (name && !used.has(name)) return part;
  return [part, ...hidden.fields(decoded(token.href)).map((field) => [" ", field])];
}

function image(token: Tokens.Image, place: Place): Part {
  const { linked, images, hidden } = place;
  const address = decoded(token.href);
  const href = hidden.write(address);
  const text = decoded(token.text);
  const label = text ? withFields(hidden.draw(text), token, place) : hidden.draw(address);
  if (!isPublic(href)) return label;
  if (images.failed.has(href)) return linked ? label : newTab(label, href);
  const picture = html`<img
    src=${href}
    alt=${hidden.write(text)}
    loading="lazy"
    referrerpolicy="no-referrer"
    @error=${() => images.fail(href)}
  />`;
  return withFields(picture, token, place);
}

function piece(token: MarkedToken, place: Place): Part {
  const { draw } = place.hidden;
  switch (token.type) {
    case "strong":
      return html`<strong>${inline(token.tokens, inside(place))}</strong>`;
    case "em":
      return html`<em>${inline(token.tokens, inside(place))}</em>`;
    case "del":
      return html`<del>${inline(token.tokens, inside(place))}</del>`;
    case "codespan":
      return html`<code>${draw(token.text)}</code>`;
    case "br":
      return html`<br />`;
    case "link":
      // An address written out in the text is taken as it stands, entities included.
      if (token.autolink) return link(draw(token.text), token.href, place);
      return withFields(
        link(inline(token.tokens, inside({ ...place, linked: true })), decoded(token.href), place),
        token,
        place,
      );
    case "image":
      return image(token, place);
    case "checkbox":
      return html`<input type="checkbox" disabled .checked=${token.checked} /> `;
    case "text":
      return draw(decoded(token.text));
    case "escape":
      return draw(token.text);
    case "html":
      return BREAK_TAG.test(token.raw) ? html`<br />` : draw(token.raw);
    default:
      return draw(token.raw);
  }
}

/** The pieces of a line, those between the tags of a style in it; a tag without its other half stays text. */
function inline(tokens: Token[], place: Place): Part[] {
  if (place.depth > DEEPEST) return [rawText(tokens, place)];
  const top: Part[] = [];
  const styles: { name: string; tag: string; content: Part[] }[] = [];
  const add = (...parts: Part[]): void => void (styles.at(-1)?.content ?? top).push(...parts);
  const giveUp = (from: number): void => {
    for (const { tag, content } of styles.splice(from)) add(place.hidden.draw(tag), ...content);
  };
  for (const token of tokens as MarkedToken[]) {
    const [, end, written = ""] = (token.type === "html" && STYLE_TAG.exec(token.raw)) || [];
    const name = written.toLowerCase();
    const style = STYLES.get(name);
    const start = end ? styles.map((open) => open.name).lastIndexOf(name) : -1;
    if (style && start >= 0) {
      giveUp(start + 1);
      add(style(styles.pop()!.content));
    } else if (style && !end && place.depth + styles.length < DEEPEST) {
      styles.push({ name, tag: token.raw, content: [] });
    } else {
      add(piece(token, place));
    }
  }
  giveUp(0);
  return top;
}

const alignment = ({ align }: Tokens.TableCell): string => `text-align: ${align ?? "start"}`;

function table({ header, rows }: Tokens.Table, place: Place): Part {
  return html`<div class="table">
    <table>
      <thead>
        <tr>
          ${header.map((cell) => html`<th style=${alignment(cell)}>${inline(cell.tokens, place)}</th>`)}
        </tr>
      </thead>
      <tbody>
        ${rows.map(
          (row) =>
            html`<tr>
              ${row.map((cell) => html`<td style=${alignment(cell)}>${inline(cell.tokens, place)}</td>`)}
            </tr>`,
        )}
      </tbody>
    </table>
  </div>`;
}

function block(token: MarkedToken, place: Place): Part {
  switch (token.type) {
    case "def":
      // Text such as `[ERROR]: Timeout` reads as a definition too.
      return place.used.has(token.tag) ? [] : html`<p>${place.hidden.draw(token.raw.trim())}</p>`;
    case "heading":
      // Below the title of the card, an h3.
      return html`<p class="heading" role="heading" aria-level=${Math.min(token.depth + 3, 6)}>
        ${inline(token.tokens, place)}
      </p>`;
    case "hr":
      return html`<hr />`;
    case "code":
      return html`<pre><code>${place.hidden.draw(token.text)}</code></pre>`;
    case "blockquote":
      return html`<blockquote>${blocks(token.tokens, inside(place))}</blockquote>`;
    case "list": {
      const items = token.items.map((item) => html`<li>${blocks(item.tokens, inside(place))}</li>`);
      return token.ordered
        ? html`<ol start=${token.start}>
            ${items}
          </ol>`
        : html`<ul>
            ${items}
          </ul>`;
    }
    case "table":
      return table(token, place);
    default:
      return piece(token, place);
  }
}

interface Section {
  open: boolean;
  summary: Part[];
  content: Part[];
  /** Between `<summary>` and `</summary>`. */
  naming: boolean;
}

const isBlank = (token: MarkedToken): boolean => token.type === "br" || (token.type === "text" && !token.raw.trim());

/** The blocks of a text; a section holds what is from its `<details>` to its `</details>`, or to the end. */
function blocks(tokens: Token[], outer: Place): Part[] {
  if (outer.depth > DEEPEST) return [rawText(tokens, outer)];
  const top: Part[] = [];
  const sections: Section[] = [];
  let ended = 0;
  const place: Place = { ...outer, end: () => (ended += 1) };
  const add = (...parts: Part[]): void => {
    const section = sections.at(-1);
    (section ? (section.naming ? section.summary : section.content) : top).push(...parts);
  };
  const close = (): void => {
    const section = sections.pop();
    if (!section) return outer.end();
    const { open, summary, content } = section;
    add(
      html`<details ?open=${open}>
        ${summary.length ? html`<summary>${summary}</summary>` : nothing}${content}
      </details>`,
    );
  };
  const tag = (end: boolean, name: string, attributes: string): void => {
    const section = sections.at(-1);
    if (name === "summary") {
      if (section) section.naming = !end;
    } else if (end) {
      close();
    } else if (place.depth + sections.length < DEEPEST) {
      sections.push({ open: /(^|\s)open\b/i.test(attributes), summary: [], content: [], naming: false });
    }
  };
  /** A line of text, which the tags of a section can stand in the middle of. */
  const addLine = (line: Token[], paragraph: boolean): void => {
    let piece: MarkedToken[] = [];
    const flush = (): void => {
      while (piece[0] && isBlank(piece[0])) piece.shift();
      while (piece.length && isBlank(piece[piece.length - 1])) piece.pop();
      if (!piece.length) return;
      const parts = inline(piece, place);
      if (paragraph && !sections.at(-1)?.naming) add(html`<p>${parts}</p>`);
      else add(...parts);
      piece = [];
    };
    for (const token of line as MarkedToken[]) {
      const match = token.type === "html" ? SECTION_TAG.exec(token.raw) : null;
      if (!match) {
        piece.push(token);
        continue;
      }
      flush();
      tag(match[1] !== "", match[2].toLowerCase(), match[3]);
    }
    flush();
  };
  for (const token of tokens as MarkedToken[]) {
    if (token.type === "paragraph") addLine(token.tokens, true);
    else if (token.type === "text") addLine(token.tokens ?? [token], false);
    else if (token.type === "html") addLine(MARKDOWN.Lexer.lexInline(token.raw.trim(), MARKDOWN.defaults), true);
    else if (token.type !== "space") add(block(token, place));
    for (; ended; ended -= 1) close();
  }
  while (sections.length) close();
  return top;
}

/** The names of the definitions that a link or an image with an address to open uses, also one masked in part. */
function usedDefinitions(tokens: Token[], hidden: Hidden): Set<string> {
  const used = new Set<string>();
  MARKDOWN.walkTokens(tokens, (token) => {
    if (token.type !== "link" && token.type !== "image") return;
    const address = decoded(token.href);
    if (!safeUrl(address) && !safeUrl(hidden.write(address))) return;
    const name = reference(token.raw);
    if (name) used.add(name);
  });
  return used;
}

/**
 * The Markdown of Home Assistant's notifications as they show it: text, links, images, lists, tables and sections to
 * unfold. It is drawn from what the parser read, never as HTML; HTML it does not know stays text. `field` draws the
 * hidden texts, which are never read as Markdown.
 */
export function markdown(text: string, images: TextImages, field?: Field): Part[] {
  const hidden = takeOut(text, field);
  try {
    const tokens = MARKDOWN.lexer(hidden.source);
    return blocks(tokens, {
      depth: 0,
      linked: false,
      images,
      used: usedDefinitions(tokens, hidden),
      hidden,
      end: () => {},
    });
  } catch {
    // The parser runs out of stack on thousands of lists or quotes inside each other.
    return [hidden.draw(hidden.source)];
  }
}
