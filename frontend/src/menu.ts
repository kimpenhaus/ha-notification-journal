import { html, nothing, type PropertyValues, type TemplateResult } from "lit";

import { icon } from "./icons";

/** One choice of a menu; a hint is a second, smaller line. */
export interface MenuItem {
  label: string;
  path: string;
  /** What a choice does; an `href` makes it a link to that address in a new tab instead. */
  action?: () => void;
  href?: string;
  disabled?: boolean;
  hint?: string;
}

/**
 * A menu that opens from a button (styled by `menuStyles`): a choice or a click outside closes it, and so does Escape.
 * `undefined` leaves an item out, `"divider"` draws a line between items, never at an end or twice.
 */
export function menu(label: string, entries: (MenuItem | "divider" | undefined)[], close: () => void): TemplateResult {
  const items = entries
    .filter((entry) => entry !== undefined)
    .filter(
      (entry, index, all) =>
        entry !== "divider" || (index > 0 && index < all.length - 1 && all[index - 1] !== "divider"),
    );
  return html`<div class="menu-backdrop" @click=${close}></div>
    <div
      class="menu"
      role="menu"
      aria-label=${label}
      @keydown=${(event: KeyboardEvent) => {
        if (event.key === "Escape") close();
      }}
    >
      ${items.map((item) =>
        item === "divider"
          ? html`<hr />`
          : item.href
            ? html`<a
                class="menu-item"
                role="menuitem"
                href=${item.href}
                target="_blank"
                rel="noopener noreferrer"
                @click=${close}
                >${icon(item.path)}<span>${item.label}</span></a
              >`
            : html`<button
                class="menu-item"
                role="menuitem"
                ?disabled=${item.disabled ?? false}
                @click=${() => {
                  close();
                  item.action?.();
                }}
              >
                ${icon(item.path)}<span>${item.label}${item.hint ? html`<small>${item.hint}</small>` : nothing}</span>
              </button>`,
      )}
    </div>`;
}

/** Moves the focus into a menu that just opened, and back to its button once it closed. */
export function focusMenu(
  root: ParentNode,
  changed: PropertyValues,
  key: string,
  open: boolean,
  trigger: string,
): void {
  if (!changed.has(key)) return;
  const target = open ? ".menu-item:not([disabled])" : changed.get(key) ? trigger : "";
  if (target) root.querySelector<HTMLElement>(target)?.focus();
}
