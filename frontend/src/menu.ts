import { html, nothing, type PropertyValues, type TemplateResult } from "lit";

import { icon } from "./icons";

/** One choice of a menu; a hint is a second, smaller line. */
export interface MenuItem {
  label: string;
  path: string;
  action: () => void;
  disabled?: boolean;
  hint?: string;
}

/**
 * A menu that opens from a button (styled by `menuStyles`): a choice or a click outside closes it, and so does Escape.
 * `undefined` leaves an item out, `"divider"` draws a line.
 */
export function menu(label: string, items: (MenuItem | "divider" | undefined)[], close: () => void): TemplateResult {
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
          : item
            ? html`<button
                class="menu-item"
                role="menuitem"
                ?disabled=${item.disabled ?? false}
                @click=${() => {
                  close();
                  item.action();
                }}
              >
                ${icon(item.path)}<span>${item.label}${item.hint ? html`<small>${item.hint}</small>` : nothing}</span>
              </button>`
            : nothing,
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
