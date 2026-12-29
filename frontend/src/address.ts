import { MASK } from "./veil";

export function navigate(path: string): void {
  history.pushState(null, "", path);
  window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
}

export function followInternal(event: MouseEvent): void {
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
  const href = (event.currentTarget as HTMLAnchorElement).getAttribute("href");
  if (!href) return;
  event.preventDefault();
  navigate(href);
}

const HTTP = /^https?:\/\//i;

/** Whether an address from a notification is a path on this Home Assistant; browsers read `/\host` as `//host`. */
export function isInternal(href: string): boolean {
  return /^\/(?![/\\])/.test(href) && !/[\t\n\r]/.test(href);
}

/**
 * An address from a notification the panel may open or load: a path on this Home Assistant or http(s). One with a hidden
 * text in it leads nowhere, or fails a login with the dots as its password.
 */
export function safeUrl(href: unknown): string | undefined {
  return typeof href === "string" && !href.includes(MASK) && (isInternal(href) || HTTP.test(href)) ? href : undefined;
}

/** What this Home Assistant serves without a login. */
const PUBLIC_PATH = /^\/(local|api\/image\/serve)\//;
/** What any Home Assistant serves only with a login: a text may name this one by another address, such as its IP. */
const LOGIN_PATH = /^\/(api\/(camera|image|media_player)_proxy(_stream)?|media\/local)\//;

/**
 * Whether an image can be loaded without a login. It is never signed, as the text may come from outside, and Home
 * Assistant counts a request without the login it needs as a failed one, up to banning the address it came from.
 * On other addresses this catches what integrations write, not a text made to get around it: a server can redirect too.
 */
export function isPublic(href: string): boolean {
  if (!safeUrl(href)) return false;
  try {
    const url = new URL(href, location.origin);
    return url.origin === location.origin ? PUBLIC_PATH.test(url.pathname) : !LOGIN_PATH.test(url.pathname);
  } catch {
    return false;
  }
}
