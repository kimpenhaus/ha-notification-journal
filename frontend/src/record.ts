import { css, html, LitElement, nothing, type PropertyValues, type TemplateResult } from "lit";
import { guard } from "lit/directives/guard.js";
import { ref } from "lit/directives/ref.js";

import { followInternal } from "./address";
import { channelLabel, type Clock, dateTimeText, dayKey, initials, shortDateTimeText, timeText } from "./format";
import {
  icon,
  mdiAccountGroupOutline,
  mdiAccountMultipleOutline,
  mdiAccountOutline,
  mdiAlertCircleOutline,
  mdiArrowLeft,
  mdiArrowRight,
  mdiBellCheckOutline,
  mdiBellOutline,
  mdiBullhornOutline,
  mdiCallSplit,
  mdiCellphone,
  mdiChatOutline,
  mdiCheck,
  mdiCheckAll,
  mdiCheckboxBlankCircleOutline,
  mdiCheckCircle,
  mdiChevronDown,
  mdiChevronRight,
  mdiClose,
  mdiCloseCircleOutline,
  mdiEyeOffOutline,
  mdiEyeOutline,
  mdiHelpCircleOutline,
  mdiHomeAssistant,
  mdiImageOffOutline,
  mdiMessageReplyTextOutline,
  mdiMonitor,
  mdiOpenInNew,
  mdiPlay,
  mdiPuzzleOutline,
  mdiReplay,
  mdiRobotOutline,
  mdiScriptTextOutline,
  mdiSendOutline,
  mdiSpeaker,
  mdiSwapHorizontal,
  mdiTagOutline,
  mdiVideoOutline,
  mdiVolumeHigh,
} from "./icons";
import type { Localize } from "./localize";
import { markdown } from "./markdown";
import {
  appData,
  fileName,
  loadable,
  type Media,
  mediaHidden,
  notificationMedia,
  notificationTag,
  type Signer,
  spokenText,
} from "./media";
import { focusMenu, menu } from "./menu";
import { controlStyles, menuStyles, surface } from "./styles";
import { errorMessage, showWhenReady } from "./util";
import { type Drawn, MASK, unmarked, veil } from "./veil";
import type {
  Answer,
  Call,
  DeviceState,
  Link,
  NotificationRecord,
  Origin,
  OriginKind,
  Recipient,
  Status,
} from "./types";

const BELL = "persistent_notification";
const SPEECH = "speech";

const ORIGIN_ICONS: Record<OriginKind, string> = {
  automation: mdiRobotOutline,
  script: mdiScriptTextOutline,
  user: mdiAccountOutline,
  integration: mdiPuzzleOutline,
  system: mdiHomeAssistant,
  unknown: mdiHelpCircleOutline,
};

/** The icon of an origin: the automation's or script's own icon if it has one, else the one of its kind. */
/** The origin a key (`origin_key` in the store) stands for, as far as the key tells. */
export function originOfKey(key: string): Origin {
  const domain = key.slice(0, key.indexOf("."));
  const kind = (
    domain === "automation" || domain === "script" || domain === "integration" ? domain : key
  ) as OriginKind;
  return {
    kind,
    entity_id: kind === "automation" || kind === "script" ? key : null,
    name: null,
    trace_key: null,
    run_id: null,
    user_id: null,
    integration: kind === "integration" ? key.slice(domain.length + 1) : null,
  };
}

/** The name of an origin by its key; Home Assistant, a user by hand and an unknown origin have none of their own. */
export function originName(localize: Localize, key: string, name: string | null): string {
  if (name) return name;
  if (key === "user") return localize("origin_by_hand");
  if (key === "system") return localize("origin_system");
  if (key === "unknown") return localize("origin_unknown");
  return key;
}

/** An origin as its chip on a card names it. */
export function originLabel(origin: Origin, userNames: Map<string, string>, localize: Localize): string {
  if (origin.kind === "automation" || origin.kind === "script") {
    return origin.name ?? origin.entity_id ?? localize(`origin_${origin.kind}`);
  }
  if (origin.kind === "user") {
    const name = origin.user_id ? userNames.get(origin.user_id) : undefined;
    return name ? localize("origin_user", { name }) : localize("origin_user_unknown");
  }
  if (origin.kind === "integration") return origin.name ?? origin.integration ?? localize("origin_integration");
  return localize(origin.kind === "system" ? "origin_system" : "origin_unknown");
}

export function originGlyph(origin: Origin, originIcons: Map<string, string>): TemplateResult {
  const own = origin.entity_id ? originIcons.get(origin.entity_id) : undefined;
  return own && customElements.get("ha-icon")
    ? html`<ha-icon .icon=${own}></ha-icon>`
    : icon(ORIGIN_ICONS[origin.kind]);
}

const DEVICE_ICONS: Partial<Record<Recipient["kind"], string>> = {
  person: mdiCellphone,
  channel: mdiCellphone,
  speaker: mdiSpeaker,
  chat: mdiChatOutline,
  entity: mdiMonitor,
};

interface Button {
  action: string;
  title: string;
}

/** The buttons a notification offered in the Companion app (`data.actions`). */
function offeredButtons(record: NotificationRecord): Button[] {
  const actions = appData(record).actions;
  if (!Array.isArray(actions)) return [];
  return actions.flatMap((item) => {
    if (!item || typeof item !== "object") return [];
    const { action, title } = item as Record<string, unknown>;
    return typeof action === "string" ? [{ action, title: typeof title === "string" ? title : action }] : [];
  });
}

function personAvatar(name: string, picture: string | null): TemplateResult {
  return picture
    ? html`<img class="avatar" src=${picture} alt="" loading="lazy" />`
    : html`<span class="avatar initials">${initials(name)}</span>`;
}

function statusNote(text: string): TemplateResult {
  return html`<p class="status-note">${text}</p>`;
}

/** What a card shows as its status: the stored one, the bell's open notification, or an answer. */
type Shown = Status | "open" | "answered";
/** A status shown by one icon: every one but mixed, which shows those of its members' states. */
type State = Exclude<Shown, "mixed">;

const STATUS_ICONS: Record<State, string> = {
  sent: mdiCheck,
  delivered: mdiCheckAll,
  unconfirmed: mdiHelpCircleOutline,
  failed: mdiAlertCircleOutline,
  replaced: mdiSwapHorizontal,
  withdrawn: mdiCloseCircleOutline,
  dismissed: mdiBellCheckOutline,
  open: mdiBellOutline,
  answered: mdiMessageReplyTextOutline,
};

/** The calls of a group to its members that are no groups themselves. */
function members(record: NotificationRecord): Call[] {
  return record.inner_calls.filter((call) => !call.group);
}

/** The states of a device, in the order they are counted. */
const DEVICE_RANK: readonly DeviceState[] = ["answered", "sent", "unconfirmed", "replaced", "withdrawn", "failed"];

/** The states the line beside *Details* counts, in its order; replaced and withdrawn only by device. */
const SUMMARY = ["failed", "unconfirmed", "replaced", "withdrawn"] as const;

/** The states the given devices are in, each with how many are in it. */
function stateCounts(states: DeviceState[]): [DeviceState, number][] {
  return DEVICE_RANK.map((state): [DeviceState, number] => [
    state,
    states.filter((other) => other === state).length,
  ]).filter(([, count]) => count);
}

/** A status as icons, with its words for the tooltip and screen readers. */
function statusPill(label: string, icons: TemplateResult | TemplateResult[]): TemplateResult {
  return html`<span class="status" role="img" aria-label=${label} title=${label}>${icons}</span>`;
}

function stateIcon(state: State): TemplateResult {
  // A status that a newer version sends to a panel still open has no icon here.
  return html`<span class="state ${state}">${icon(STATUS_ICONS[state] ?? mdiHelpCircleOutline)}</span>`;
}

/** Whether it counts as failed: it failed, or a device of its mixed group did. */
function failed(record: NotificationRecord): boolean {
  return record.counts_as === "failed";
}

function errorLine(text: Drawn): TemplateResult {
  return html`<p class="error">${icon(STATUS_ICONS.failed)}<span>${text}</span></p>`;
}

/** In place of the error of a push the push server did not confirm in time; the error itself shows on hover. */
function unconfirmedLine(text: string, error: string): TemplateResult {
  return html`<p class="error unconfirmed" title=${error}>${icon(STATUS_ICONS.unconfirmed)}${text}</p>`;
}

const CLEAR = "clear_notification";
/** The words of a link to another notification, by the side it is on and whether the tag withdrew. */
const LINK_TEXTS = {
  earlier: { replaced: "link_replaces", withdrawn: "link_withdraws" },
  later: { replaced: "link_replaced_by", withdrawn: "link_withdrawn_by" },
} as const;

/** A call under a group, with the calls it made in its turn. */
interface Node {
  call: Call;
  children: Node[];
}

/**
 * The calls of a group as a tree: each under the group that made it, those whose group is not known, from an earlier
 * version, under the notification's group.
 */
function tree(record: NotificationRecord): Node[] {
  const calls = record.inner_calls;
  const placed = new Set<Call>();
  const under = (group: string, root: boolean): Node[] => {
    const made = calls.filter((call) => !placed.has(call) && (call.parent === group || (root && !call.parent)));
    for (const call of made) placed.add(call);
    return made.map((call) => ({ call, children: call.group ? under(call.channel, false) : [] }));
  };
  const nodes = under(record.group!, true);
  return [...nodes, ...calls.filter((call) => !placed.has(call)).map((call) => ({ call, children: [] }))];
}

function deviceIcon(recipient: Recipient | undefined): string {
  return (recipient && DEVICE_ICONS[recipient.kind]) ?? mdiCellphone;
}

const JSON_TOKEN = /("(?:\\.|[^"\\])*")(\s*:)?|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|\b(true|false|null)\b|([{}[\],])/g;

/** Data as indented JSON, its keys, texts, numbers and other values and its punctuation each in a colour. */
function highlightJson(value: unknown, draw: (text: string) => Drawn): (string | TemplateResult)[] {
  const text = JSON.stringify(value, null, 2);
  const parts: (string | TemplateResult)[] = [];
  let last = 0;
  for (const match of text.matchAll(JSON_TOKEN)) {
    parts.push(text.slice(last, match.index));
    const [, quoted, colon, number, literal, punctuation] = match;
    if (quoted !== undefined) {
      parts.push(html`<span class=${colon ? "json-key" : "json-string"}>${draw(quoted)}</span>`);
      if (colon) parts.push(html`<span class="json-punctuation">${colon}</span>`);
    } else if (number !== undefined) parts.push(html`<span class="json-number">${number}</span>`);
    else if (literal !== undefined) parts.push(html`<span class="json-literal">${literal}</span>`);
    else parts.push(html`<span class="json-punctuation">${punctuation}</span>`);
    last = match.index + match[0].length;
  }
  parts.push(text.slice(last));
  return parts;
}

/** Loads the first frame of a video only once its card is on the screen. */
const frames = new IntersectionObserver((entries) => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    const video = entry.target as HTMLVideoElement;
    frames.unobserve(video);
    if (video.dataset.src) video.src = video.dataset.src;
  }
});

export class NotificationJournalRecord extends LitElement {
  static override properties = {
    record: { attribute: false },
    localize: { attribute: false },
    clock: { attribute: false },
    admin: { type: Boolean },
    userNames: { attribute: false },
    originIcons: { attribute: false },
    showDate: { type: Boolean },
    _details: { state: true },
    _data: { state: true },
    _playing: { state: true },
    _viewing: { state: true },
    _failed: { state: true },
    _sources: { state: true },
    sign: { attribute: false },
    resend: { attribute: false },
    sendTo: { attribute: false },
    toggleHidden: { attribute: false },
    marked: { attribute: false },
    _resend: { state: true },
    _sendMenu: { state: true },
    _confirming: { state: true },
    selectable: { type: Boolean },
    selected: { type: Boolean },
    highlighted: { type: Boolean },
  };

  declare record: NotificationRecord;
  declare localize: Localize;
  declare clock: Clock;
  declare admin: boolean;
  declare userNames: Map<string, string>;
  declare originIcons: Map<string, string>;
  declare showDate: boolean;
  declare _details: boolean;
  declare _data: boolean;
  declare _playing: boolean;
  declare _viewing: boolean;
  private _pressedOutside = false;
  declare _failed: ReadonlySet<string>;
  declare _sources: ReadonlyMap<string, string>;
  declare sign: Signer | undefined;
  /** Sends a notify notification again as it was, a failed one only to what failed; only given to administrators. */
  declare resend: ((recordId: string) => Promise<unknown>) | undefined;
  /** Opens the dialog that sends the notification to targets to pick; only given to administrators. */
  declare sendTo: ((record: NotificationRecord) => void) | undefined;
  /** Shows the hidden texts of the notification, or hides them again. */
  declare toggleHidden: ((recordId: string) => void) | undefined;
  /** The notification with its hidden texts as they are, marked, once they are shown; `record` has them unmarked. */
  declare marked: NotificationRecord | undefined;
  declare _resend: "sending" | "sent" | { error: string } | undefined;
  declare _sendMenu: boolean;
  declare _confirming: boolean;
  private _found: Media = {};
  private _frame: Element | undefined;
  declare selectable: boolean;
  declare selected: boolean;
  /** Picked from a link on another card: shown highlighted for a moment. */
  declare highlighted: boolean;

  constructor() {
    super();
    this.admin = false;
    this.userNames = new Map();
    this.originIcons = new Map();
    this.showDate = false;
    this._details = false;
    this._data = false;
    this._playing = false;
    this._viewing = false;
    this._failed = new Set();
    this._sources = new Map();
    this.selectable = false;
    this.selected = false;
    this.highlighted = false;
    this._sendMenu = false;
    this._confirming = false;
  }

  override render(): TemplateResult {
    const record = this.record;
    const localize = this.localize;
    const open = record.source === BELL && record.status === "sent";
    const spoken = record.source === SPEECH || spokenText(record) !== undefined;
    const statusText = open ? localize("status_open") : localize(`status_${record.status}`);
    const title = record.title || localize(spoken ? "untitled_speech" : "untitled");
    const shown: Shown = open ? "open" : record.shown;
    const tagged = notificationTag(record) !== undefined;
    const delivered = record.source !== BELL;
    return html`
      <article
        class="card ${shown} ${shown === "mixed" ? (record.counts_as ?? "") : ""} ${this.selectable ? "selectable" : ""} ${this.selected ? "selected" : ""} ${this.highlighted ? "highlighted" : ""}"
        @click=${this._clicked}
      >
        ${
          this.selectable
            ? html`<div
                class="check"
                role="checkbox"
                tabindex="0"
                aria-checked=${this.selected ? "true" : "false"}
                aria-label=${title}
                @keydown=${this._checkKey}
              >
                ${icon(this.selected ? mdiCheckCircle : mdiCheckboxBlankCircleOutline)}
              </div>`
            : nothing
        }
        <div class="body">
          <div class="meta">
            <span class="who">
              ${this._origin()}
              ${
                spoken
                  ? html`<span class="spoken" title=${localize("untitled_speech")}
                      >${icon(mdiBullhornOutline, localize("untitled_speech"))}</span
                    >`
                  : nothing
              }
            </span>
            <span class="stamp">
              ${this._status(shown)}
              <time datetime=${record.time} title=${dateTimeText(this.clock, record.time)}
                >${this.showDate ? shortDateTimeText(this.clock, record.time) : timeText(this.clock, record.time)}</time
              >
            </span>
          </div>
          <div class="content">
            <h3 class=${record.title ? "" : "untitled"}>${record.title ? this._text(this._texts.title!) : title}</h3>
            ${this._message()} ${tagged ? nothing : this._statusNote(statusText)}
            ${delivered ? nothing : this._error(this._texts)}
            ${record.resent_from ? statusNote(this.localize("resent_note")) : nothing} ${this._sentAgain()}
            ${this._media()} ${this._buttons()}
          </div>
          <div class="details-area">
            <div class="details-row">
              <button
                class="more details"
                aria-expanded=${this._details ? "true" : "false"}
                aria-controls="details"
                @click=${() => (this._details = !this._details)}
              >
                ${icon(this._details ? mdiChevronDown : mdiChevronRight)}${localize("show_details")}
              </button>
              ${this._details ? nothing : this._summary()}
            </div>
            ${
              this._details
                ? html`<div class="details" id="details">
                    ${delivered ? this._delivery() : nothing} ${this._tagSection(statusText)} ${this._technical()}
                  </div>`
                : nothing
            }
          </div>
          <div class="footer">${this._send()}</div>
        </div>
      </article>
      ${this._viewing ? this._viewer() : nothing}
    `;
  }
  protected override updated(changed: PropertyValues): void {
    super.updated(changed);
    focusMenu(this.renderRoot, changed, "_sendMenu", this._sendMenu, ".more-targets");
    if (changed.has("_confirming")) {
      const target = this._confirming ? ".confirm .cancel" : changed.get("_confirming") ? ".send > button" : "";
      if (target) this.renderRoot.querySelector<HTMLElement>(target)?.focus();
    }
  }

  protected override willUpdate(changed: PropertyValues): void {
    super.willUpdate(changed);
    if (changed.has("highlighted") && this.highlighted) this._details = true;
    if (this.selectable) this._sendMenu = false;
    if (this.selectable || !this.resend || changed.has("record")) this._confirming = false;
    if (!changed.has("record") && !changed.has("sign")) return;
    const media = notificationMedia(this.record);
    const found = this._found;
    if (
      changed.has("sign") ||
      media.image !== found.image ||
      media.video !== found.video ||
      media.audio !== found.audio
    ) {
      this._found = media;
      this._resolve(media);
    }
  }

  private _fail(address: string): void {
    this._failed = new Set([...this._failed, address]);
  }

  /** Resolves where to load the media from, signing paths on this Home Assistant. */
  private _resolve(media: Media): void {
    const sources = new Map<string, string>();
    const pending: Promise<[string, string]>[] = [];
    for (const address of [media.image, media.video, media.audio]) {
      if (!address) continue;
      const source = loadable(address, this.sign);
      if (typeof source === "string") sources.set(address, source);
      else pending.push(source.then((path) => [address, path]));
    }
    this._sources = sources;
    if (!pending.length) return;
    void Promise.all(pending).then((entries) => {
      if (this._found === media) this._sources = new Map([...sources, ...entries]);
    });
  }

  private readonly _observeFrame = (video: Element | undefined): void => {
    if (this._frame) frames.unobserve(this._frame);
    this._frame = video;
    if (video) frames.observe(video);
  };

  private _usable(address: string | undefined): string | undefined {
    return address && !this._failed.has(address) ? address : undefined;
  }

  /** An image, or a video with the image or its first frame as preview; a link for audio and what cannot load. */
  private _media(): TemplateResult | typeof nothing {
    const { image, video, audio } = this._found;
    const hidden = Boolean(this.record.hidden) && mediaHidden(this.record);
    if (!image && !video && !audio && !hidden) return nothing;
    const localize = this.localize;
    const poster = this._usable(image);
    const playable = this._usable(video);
    return html`<div class="media">
      ${
        playable
          ? this._video(playable, poster)
          : html`${
              poster
                ? this._image(poster)
                : image
                  ? this._mediaLink(image, mdiImageOffOutline, localize("open_image"), true)
                  : nothing
            }
            ${video ? this._mediaLink(video, mdiVideoOutline, localize("play_video"), true) : nothing}`
      }
      ${audio ? this._mediaLink(audio, mdiVolumeHigh, localize("play_audio")) : nothing}
      ${hidden ? html`<span class="media-hidden">${icon(mdiImageOffOutline)}${this._field(MASK)}</span>` : nothing}
    </div>`;
  }

  private _mediaLink(address: string, glyph: string, label: string, unavailable = false): TemplateResult {
    const note = unavailable ? `${this.localize("media_unavailable")} · ` : "";
    return html`<a
      class="chip link media-link"
      href=${this._sources.get(address) ?? address}
      target="_blank"
      rel="noopener noreferrer"
      >${icon(glyph)}${label}<span class="media-name">· ${note}${fileName(address)}</span></a
    >`;
  }

  private _image(address: string): TemplateResult | typeof nothing {
    const source = this._sources.get(address);
    if (!source) return nothing;
    return html`<a
      class="preview"
      href=${source}
      target="_blank"
      rel="noopener noreferrer"
      title=${this.localize("open_image")}
      @click=${(event: MouseEvent) => {
        if (event.defaultPrevented || event.button !== 0) return;
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        this._viewing = true;
      }}
      ><img src=${source} alt="" loading="lazy" @error=${() => this._fail(address)}
    /></a>`;
  }

  /** The image in full size above the panel; closes with Esc, a click on the backdrop or the close button. */
  private _viewer(): TemplateResult | typeof nothing {
    const address = this._found.image;
    const source = address && this._sources.get(address);
    if (!address || !source) return nothing;
    const localize = this.localize;
    const outside = (event: MouseEvent) => {
      const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
      return (
        event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom
      );
    };
    return html`<dialog
      class="viewer"
      ${ref(this._showViewer)}
      @close=${() => (this._viewing = false)}
      @pointerdown=${(event: PointerEvent) => (this._pressedOutside = outside(event))}
      @click=${(event: MouseEvent) => {
        if (this._pressedOutside && outside(event)) (event.currentTarget as HTMLDialogElement).close();
      }}
    >
      <header>
        <span class="viewer-title">${this.record.title || fileName(address)}</span>
        <a
          class="icon-button"
          href=${source}
          target="_blank"
          rel="noopener noreferrer"
          title=${localize("open_in_new_tab")}
          >${icon(mdiOpenInNew, localize("open_in_new_tab"))}</a
        >
        <button class="icon-button" title=${localize("close")} autofocus @click=${() => (this._viewing = false)}>
          ${icon(mdiClose, localize("close"))}
        </button>
      </header>
      <img src=${source} alt=${fileName(address)} />
    </dialog>`;
  }

  private readonly _showViewer = (element: Element | undefined): void => {
    if (!(element instanceof HTMLDialogElement)) {
      this._viewing = false;
      return;
    }
    showWhenReady(this, element);
  };

  private _video(address: string, poster: string | undefined): TemplateResult | typeof nothing {
    const source = this._sources.get(address);
    if (!source) return nothing;
    const posterSource = poster ? this._sources.get(poster) : undefined;
    if (this._playing) {
      return html`<video
        class="player"
        src=${source}
        poster=${posterSource ?? nothing}
        controls
        autoplay
        playsinline
        @error=${() => {
          this._playing = false;
          this._fail(address);
        }}
      ></video>`;
    }
    return html`<button
      class="preview video"
      title=${this.localize("play_video")}
      @click=${() => (this._playing = true)}
    >
      ${
        poster
          ? html`<img src=${posterSource ?? nothing} alt="" loading="lazy" @error=${() => this._fail(poster)} />`
          : html`<video
              class="frame"
              data-src="${source}#t=0.1"
              preload="metadata"
              muted
              playsinline
              ${ref(this._observeFrame)}
              @error=${() => this._fail(address)}
            ></video>`
      }
      <span class="play">${icon(mdiPlay)}</span>
      <span class="caption">${fileName(address)}</span>
    </button>`;
  }

  /**
   * The tag; below it, the note on when and by what a tag replaced or withdrew this notification on all its devices,
   * unless a link to what did it last stands below; then the links both ways.
   */
  private _tagSection(statusText: string): TemplateResult | typeof nothing {
    const tag = notificationTag(this.record);
    if (!tag) return nothing;
    // While selecting, a tap anywhere on the card selects it; the tag does not filter then.
    const chip = this.selectable
      ? html`<span class="chip tag">${icon(mdiTagOutline)}${tag}</span>`
      : html`<button
          class="chip tag"
          title=${this.localize("filter_by_tag")}
          @click=${() =>
            this.dispatchEvent(new CustomEvent("notification-tag", { detail: { tag }, bubbles: true, composed: true }))}
        >
          ${icon(mdiTagOutline)}${tag}
        </button>`;
    const { status_time, links } = this.record;
    // A link to what replaced or withdrew it last already says so; that call's time is the time of the status.
    const linked = links?.replaced_by.some((link) => link.time === status_time);
    const note = linked ? nothing : this._statusNote(statusText);
    return html`<section>
      <h4>${this.localize("tag")}</h4>
      ${chip}${note} ${this._links()}
    </section>`;
  }

  private readonly _checkKey = (event: KeyboardEvent): void => {
    if (event.key !== " " && event.key !== "Enter") return;
    event.preventDefault();
    this._select();
  };

  private _select(): void {
    this.dispatchEvent(
      new CustomEvent("notification-select", { detail: { id: this.record.id }, bubbles: true, composed: true }),
    );
  }

  private _clicked(event: MouseEvent): void {
    if (!this.selectable) return;
    const interactive = event
      .composedPath()
      .some(
        (target) => target instanceof Element && target.matches("a, button, video, input, select, summary, textarea"),
      );
    if (interactive) return;
    this._select();
  }

  /**
   * The status as one icon; for devices in different states the mark *By device* in the colour of the worst of them,
   * each device showing its own, with how many are in each state in its words.
   */
  private _status(shown: Shown): TemplateResult {
    const localize = this.localize;
    if (shown !== "mixed") return statusPill(localize(`status_${shown}`), stateIcon(shown));
    const counts = stateCounts(Object.values(this.record.device_states)).map(([state, count]) =>
      localize("status_count", { status: localize(`status_${state}`), count }),
    );
    const label = counts.length ? `${localize("status_mixed")} (${counts.join(", ")})` : localize("status_mixed");
    return statusPill(label, html`<span class="state by-device">${icon(mdiCallSplit)}</span>`);
  }

  /** Whether each device shows its own state: they are in different ones. */
  private get _byDevice(): boolean {
    return this.record.shown === "mixed";
  }

  /**
   * The state of a device as its icon, the state in words on hover: for each device when they are in different states,
   * else for a call that ended other than its device (one of two calls to it failed); with the time a tag ended it.
   */
  private _mark(call: Call): TemplateResult | typeof nothing {
    const device = this.record.device_states[call.channel];
    const { state } = call;
    if (!this._byDevice && (!device || state === device)) return nothing;
    const label = this.localize(`status_${state}`);
    const ended = call.ended && call.ended_time && state === call.ended;
    return html`<span class="device-state" role="img" aria-label=${label} title=${label}
      >${stateIcon(state)}${ended ? html`<time>${this._timeOf(call.ended_time!)}</time>` : nothing}</span
    >`;
  }

  /** A time of the same day as the notification as the time, else with its date. */
  private _timeOf(time: string): string {
    const sameDay = dayKey(this.clock, time) === dayKey(this.clock, this.record.time);
    return sameDay ? timeText(this.clock, time) : shortDateTimeText(this.clock, time);
  }

  private _statusNote(statusText: string): TemplateResult | typeof nothing {
    const record = this.record;
    // A mixed notification changed on some of its devices only: the note would name the wrong status.
    if (!record.status_time || record.status === "mixed") return nothing;
    const time = this._timeOf(record.status_time);
    const name = record.status_by ? this._originName(record.status_by) : undefined;
    const values = { status: statusText, time, name: name ?? "" };
    const text = this.localize(name ? "status_note_by" : "status_note", values);
    return statusNote(text);
  }

  /**
   * The earlier notifications this one replaced or withdrew with its tag, then the newer ones that replaced or withdrew
   * it, each a link to its card.
   */
  private _links(): TemplateResult | typeof nothing {
    const { replaces = [], replaced_by = [] } = this.record.links ?? {};
    if (!replaces.length && !replaced_by.length) return nothing;
    const withdraws = this.record.message === CLEAR;
    return html`<div class="links">
      ${replaces.map((link) => this._link(link, "earlier", withdraws))}
      ${replaced_by.map((link) => this._link(link, "later", link.message === CLEAR))}
    </div>`;
  }

  /**
   * A link to another notification's card: whether it is earlier or later and whether the tag replaced or withdrew, as
   * icons, its title, or its text, and when it was sent; the same in words on hover.
   */
  private _link(link: Link, side: keyof typeof LINK_TEXTS, withdrawn: boolean): TemplateResult {
    const time = this._timeOf(link.time);
    const name = link.title || link.message || this.localize("untitled");
    const label = this.localize(LINK_TEXTS[side][withdrawn ? "withdrawn" : "replaced"], {
      name,
      time,
    });
    return html`<button
      class="chip relation ${side}"
      title=${label}
      aria-label=${label}
      @click=${() =>
        this.dispatchEvent(
          new CustomEvent("notification-jump", {
            detail: { id: link.id, time: link.time },
            bubbles: true,
            composed: true,
          }),
        )}
    >
      ${icon(side === "later" ? mdiArrowRight : mdiArrowLeft)}${icon(withdrawn ? mdiCloseCircleOutline : mdiSwapHorizontal)}
      <span>${name}</span><span class="by">· ${time}</span>
    </button>`;
  }

  /** What the card draws its texts from. */
  private get _texts(): NotificationRecord {
    return this.marked ?? this.record;
  }

  /** The line for an error: the error itself, or the note for a push the push server did not confirm in time. */
  private _error({ error, unconfirmed }: Pick<Call, "error" | "unconfirmed">): TemplateResult | typeof nothing {
    if (!error) return nothing;
    if (unconfirmed) return unconfirmedLine(this.localize("unconfirmed_note"), unmarked(error));
    return errorLine(this._text(error));
  }

  private _message(): TemplateResult | typeof nothing {
    const record = this._texts;
    if (!record.message) return nothing;
    if (record.source === BELL) {
      const images = { failed: this._failed, fail: (address: string) => this._fail(address) };
      return html`<div class="message formatted">
        ${guard([record.message, this._failed, this.selectable], () =>
          markdown(record.message, images, record.hidden ? this._field : undefined),
        )}
      </div>`;
    }
    const text = this._text(spokenText(record) ?? record.message);
    return html`<p class="message ${this._details ? "" : "clamp"}">${text}</p>`;
  }

  /** A text of a notification, a field to click for each hidden one in it. */
  private _text(text: string): Drawn {
    return this.record.hidden ? veil(text, this._field) : text;
  }

  /** A hidden text; a click shows all of the notification, the next one hides them again. */
  private readonly _field = (text: string): TemplateResult => {
    const shown = Boolean(this.marked);
    const face = html`${text}${icon(shown ? mdiEyeOffOutline : mdiEyeOutline)}`;
    // While selecting, a tap anywhere on the card selects it.
    if (this.selectable) return html`<span class="veil">${face}</span>`;
    const label = this.localize(shown ? "hide_hidden" : "show_hidden");
    const name = shown ? nothing : label;
    return html`<button class="veil" title=${label} aria-label=${name} @click=${this._toggleHidden}>${face}</button>`;
  };

  private readonly _toggleHidden = (event: Event): void => {
    // It can stand in a link or the head of a section.
    event.preventDefault();
    event.stopPropagation();
    this.toggleHidden?.(this.record.id);
  };

  private _buttons(): TemplateResult | typeof nothing {
    const record = this._texts;
    const buttons = offeredButtons(record);
    if (!buttons.length) return nothing;
    const answers = record.answers;
    const single = answers.length === 1 ? answers[0] : undefined;
    return html`<div class="actions">
      <div class="buttons">
        ${buttons.map((button) => {
          const chosen = answers.filter((answer) => answer.action === button.action);
          if (!chosen.length) return html`<span class="button">${this._text(button.title)}</span>`;
          const by = single ? `${this._answerer(single).name}, ${this._timeOf(single.time)}` : String(chosen.length);
          return html`<span class="button chosen"
            >${icon(mdiCheck)}${this._text(button.title)}<span class="by">· ${by}</span></span
          >`;
        })}
      </div>
      ${single?.reply_text ? this._reply(single) : nothing}
      ${
        answers.length > 1
          ? html`<ul class="answers">
              ${answers.map((answer) => this._answerRow(answer, buttons))}
            </ul>`
          : nothing
      }
    </div>`;
  }

  private _answerer(answer: Answer): { id: string; name: string; picture: string | null } {
    const record = this.record;
    const person = answer.user_id
      ? [...record.recipients, ...record.inner_calls.flatMap((call) => call.recipients)].find(
          (recipient) => recipient.user_id === answer.user_id,
        )
      : undefined;
    if (person) return person;
    const id = answer.user_id ?? "";
    return {
      id,
      name: (answer.user_id && this.userNames.get(answer.user_id)) || this.localize("someone"),
      picture: null,
    };
  }

  private _reply(answer: Answer): TemplateResult {
    const who = this._answerer(answer);
    return html`<div class="reply">
      ${personAvatar(who.name, who.picture)}
      <p>${this._text(answer.reply_text!)}<span class="by">${who.name}, ${this._timeOf(answer.time)}</span></p>
    </div>`;
  }

  private _answerRow(answer: Answer, buttons: Button[]): TemplateResult {
    const who = this._answerer(answer);
    const title = buttons.find((button) => button.action === answer.action)?.title ?? answer.action;
    return html`<li>
      ${personAvatar(who.name, who.picture)}
      <span
        >${who.name}:
        <b>${this._text(title)}</b
        >${answer.reply_text ? html` ${this._text(this.localize("quoted", { text: answer.reply_text }))}` : nothing}</span
      >
      <span class="by">${this._timeOf(answer.time)}</span>
    </li>`;
  }

  private _originName(origin: Origin): string | undefined {
    if (origin.kind === "automation" || origin.kind === "script") return origin.name ?? origin.entity_id ?? undefined;
    if (origin.kind === "user") return origin.user_id ? this.userNames.get(origin.user_id) : undefined;
    if (origin.kind === "integration") return origin.name ?? origin.integration ?? undefined;
    if (origin.kind === "system") return this.localize("origin_system");
    return undefined;
  }

  private _origin(): TemplateResult {
    const origin = this.record.origin;
    const localize = this.localize;
    if (origin.kind === "automation" || origin.kind === "script") {
      const label = html`${originGlyph(origin, this.originIcons)}
        <span>${origin.name ?? origin.entity_id ?? localize(`origin_${origin.kind}`)}</span>`;
      const path = this.record.trace_path;
      if (this.admin && path) {
        return html`<a class="chip origin link" href=${path} title=${localize("open_trace")} @click=${followInternal}
          >${label}${icon(mdiOpenInNew)}</a
        >`;
      }
      return html`<span class="chip origin" title=${localize(`origin_${origin.kind}`)}>${label}</span>`;
    }
    if (origin.kind === "user") {
      const name = origin.user_id ? this.userNames.get(origin.user_id) : undefined;
      return html`<span class="chip origin"
        >${originGlyph(origin, this.originIcons)}${name ? localize("origin_user", { name }) : localize("origin_user_unknown")}</span
      >`;
    }
    if (origin.kind === "integration") {
      return html`<span class="chip origin" title=${localize("origin_integration")}
        >${originGlyph(origin, this.originIcons)}<span>${origin.name ?? origin.integration}</span></span
      >`;
    }
    if (origin.kind === "system") {
      return html`<span class="chip origin"
        >${originGlyph(origin, this.originIcons)}${localize("origin_system")}</span
      >`;
    }
    return html`<span class="chip origin muted"
      >${originGlyph(origin, this.originIcons)}${localize("origin_unknown")}</span
    >`;
  }

  /** The error of the whole call, or the note on its unconfirmed push unless an answer showed it arrived. */
  private _recordError(): TemplateResult | typeof nothing {
    const record = this._texts;
    return record.unconfirmed && record.shown === "answered" ? nothing : this._error(record);
  }

  /** Where it went: the group as a tree of the calls it made, each group a level, or the devices or recipients. */
  private _delivery(): TemplateResult {
    const record = this._texts;
    let body: TemplateResult;
    if (record.group) {
      const root: Call = { channel: record.group, recipients: [], context_id: "", group: true, state: "sent" };
      const carried = record.inner_calls.some((call) => call.error);
      body = html`<ul class="tree">
        <li>${this._node({ call: root, children: tree(record) })}</li>
      </ul>`;
      if (!carried) body = html`${body}${this._recordError()}`;
    } else {
      const calls = members(record);
      const carried = calls.some((call) => call.error);
      const single = calls.length <= 1 && record.recipients.length <= 1;
      const rows = calls.length
        ? calls.map((call) => this._node({ call, children: [] }))
        : record.recipients.length
          ? record.recipients.map((recipient) => this._recipientNode(recipient))
          : [this._channelNode()];
      body = html`<ul class="tree flat">
          ${rows.map((row) => html`<li>${row}</li>`)}
        </ul>
        ${carried ? nothing : html`<div class=${single ? "under" : ""}>${this._recordError()}</div>`}`;
    }
    return html`<section>
      <h4>${this.localize("delivery")}</h4>
      ${body}
    </section>`;
  }

  /** A call: its device or group by name, the people it reached, its state, its error, and below it the calls it made. */
  private _node(node: Node): TemplateResult {
    const call = node.call;
    const own = call.recipients.find((recipient) => recipient.id === call.channel && recipient.kind !== "person");
    const people = call.recipients.filter((recipient) => recipient.id !== call.channel);
    const ended = Boolean(call.ended);
    // A device is named by the people it reached, a group by its own name with its people beside it.
    const named = !call.group && people.length;
    const name = named
      ? people.map((recipient) => recipient.name).join(", ")
      : (own?.name ?? channelLabel(call.channel));
    return html`<div class="node">
        ${icon(call.group ? mdiAccountGroupOutline : deviceIcon(call.recipients[0]))}
        <span class="device" title=${call.channel}>${name}</span>
        ${named ? nothing : people.map((recipient) => html`<span class="person">${recipient.name}</span>`)}
        ${call.group ? nothing : this._mark(call)}
      </div>
      <div class=${ended ? "ended" : ""}>${call.state === "answered" ? nothing : this._error(call)}</div>
      ${
        node.children.length
          ? html`<ul>
              ${node.children.map((child) => html`<li>${this._node(child)}</li>`)}
            </ul>`
          : nothing
      }`;
  }

  /** A recipient of a notification without calls of its own, such as a chat or a speaker. */
  private _recipientNode(recipient: Recipient): TemplateResult {
    if (recipient.kind === "everyone") {
      return html`<div class="node" title=${this.localize("everyone_hint")}>
        ${icon(mdiAccountMultipleOutline)}<span class="device">${this.localize("everyone")}</span>
      </div>`;
    }
    return html`<div class="node">
      ${icon(deviceIcon(recipient))}<span
        class="device"
        title=${recipient.kind === "person" ? this.record.channel : recipient.id}
        >${recipient.name}</span
      >
    </div>`;
  }

  /** The channel of a notification that names no recipient. */
  private _channelNode(): TemplateResult {
    const channel = this.record.channel;
    return html`<div class="node" title=${this.localize("channel")}>
      ${icon(mdiBellOutline)}<span class="device">${channelLabel(channel)}</span>
    </div>`;
  }

  /** What sending again from this card did: a note once sent, the error when it failed. */
  private _sentAgain(): TemplateResult | typeof nothing {
    const state = this._resend;
    if (state === "sent") return statusNote(this.localize("resent_done"));
    return typeof state === "object" ? errorLine(state.error) : nothing;
  }

  /**
   * One button for sending: a notify notification goes again as it was after one question in the card (a failed one
   * only to what failed), its menu also sends it to others; any other notification is sent to the recipients picked.
   */
  private _send(): TemplateResult | typeof nothing {
    const record = this.record;
    const localize = this.localize;
    const notify = record.source === "notify";
    if (this.selectable || !(notify ? this.resend : this.sendTo)) return this._sendDisabled(notify);
    const sending = this._resend === "sending";
    const face = this._sendFace(notify, sending);
    if (!notify) {
      return html`<button class="send" @click=${() => this.sendTo!(record)}>${icon(face.path)}${face.text}</button>`;
    }
    const { tone } = face;
    let question = localize("confirm_send_again");
    let hint: string | undefined;
    if (tone === "failed") {
      question = localize("confirm_resend");
      hint = localize("only_failed");
    } else if (record.counts_as === "unconfirmed" && !record.answers.length) {
      question = localize("confirm_resend_unconfirmed");
      if (record.inner_calls.some((call) => call.unconfirmed)) hint = localize("only_unconfirmed");
    }
    if (this._confirming) {
      return html`<div
        class="confirm ${tone}"
        role="alertdialog"
        aria-label=${question}
        @keydown=${(event: KeyboardEvent) => {
          if (event.key === "Escape") this._confirming = false;
        }}
      >
        <span>${question}</span>
        <button class="text-button cancel" @click=${() => (this._confirming = false)}>${localize("cancel")}</button>
        <button class="primary-button" @click=${this._confirmed}>${localize("send")}</button>
      </div>`;
    }
    return html`<span class="send ${tone}">
        <button ?disabled=${sending} @click=${this._ask}>${icon(face.path)}${face.text}</button>
        ${
          this.sendTo
            ? html`<button
                class="more-targets"
                title=${localize("more_targets")}
                aria-haspopup="menu"
                aria-expanded=${this._sendMenu ? "true" : "false"}
                @click=${() => (this._sendMenu = !this._sendMenu)}
              >
                ${icon(mdiChevronDown, localize("more_targets"))}
              </button>`
            : nothing
        }
      </span>
      ${
        this._sendMenu
          ? menu(
              localize("more_targets"),
              [
                {
                  label: localize("same_recipients"),
                  path: mdiReplay,
                  action: this._ask,
                  disabled: sending,
                  hint,
                },
                { label: localize("send_to_others"), path: mdiSendOutline, action: () => this.sendTo!(record) },
              ],
              () => (this._sendMenu = false),
            )
          : nothing
      }`;
  }

  /** The send button as an administrator has it, so every card looks the same; it says why it does nothing. */
  private _sendDisabled(notify: boolean): TemplateResult {
    const face = this._sendFace(notify);
    const hint = this.admin ? undefined : this.localize("admins_only");
    return html`<span class="send off ${face.tone}">
      <button aria-disabled="true" title=${hint ?? nothing}>${icon(face.path)}${face.text}</button>
      ${notify ? html`<button aria-disabled="true" title=${hint ?? nothing}>${icon(mdiChevronDown)}</button>` : nothing}
    </span>`;
  }

  /** The send button's icon and words: send to others for what no notify action sent, else send it again, in the
   * `failed` tone to send again what failed. */
  private _sendFace(notify: boolean, sending = false): { path: string; text: string; tone: string } {
    if (!notify) return { path: mdiSendOutline, text: this.localize("send_to"), tone: "" };
    const again = failed(this.record);
    const text = this.localize(sending ? "resending" : again ? "resend" : "send_again");
    return { path: mdiReplay, text, tone: again ? "failed" : "" };
  }

  private readonly _ask = (): void => {
    if (this._resend !== "sending") this._confirming = true;
  };

  private readonly _confirmed = (): void => {
    this._confirming = false;
    if (this._resend !== "sending") void this._sendAgainNow();
  };

  private readonly _sendAgainNow = async (): Promise<void> => {
    this._resend = "sending";
    try {
      await this.resend!(this.record.id);
      this._resend = "sent";
    } catch (error) {
      this._resend = { error: this.localize("resend_failed", { message: errorMessage(error) }) };
    }
  };

  /** Beside the closed details, what went wrong or what a tag did on some devices, counted. */
  private _summary(): TemplateResult | typeof nothing {
    const record = this.record;
    const localize = this.localize;
    const states = Object.values(record.device_states);
    if (!states.length) {
      const state = record.shown;
      if (state !== "failed" && state !== "unconfirmed") return nothing;
      return html`<span class="summary ${state}">${icon(STATUS_ICONS[state])}${localize(`status_${state}`)}</span>`;
    }
    const total = states.length;
    const counts = new Map(stateCounts(states));
    return html`${SUMMARY.map((state) => {
      const count = counts.get(state);
      if (!count || (state !== "failed" && state !== "unconfirmed" && !this._byDevice)) return nothing;
      const text = localize(`${state}_calls`, { count, total });
      return html`<span class="summary ${state}">${icon(STATUS_ICONS[state])}${text}</span>`;
    })}`;
  }

  /** When and how it was recorded, its IDs, and its data, which opens on its own. */
  private _technical(): TemplateResult {
    const record = this.record;
    const localize = this.localize;
    const rows: [string, unknown][] = [
      [localize("time"), dateTimeText(this.clock, record.time)],
      [localize("source"), record.source],
      [localize("notification_id"), record.source_ref ? html`<code>${record.source_ref}</code>` : null],
      [localize("context"), html`<code class="context" title=${record.context_id}>${record.context_id}</code>`],
      [localize("recorded"), record.origin.imported ? localize("imported") : null],
      [
        localize("data"),
        record.data
          ? html`<button
              class="link data-toggle"
              aria-expanded=${this._data ? "true" : "false"}
              @click=${() => (this._data = !this._data)}
            >
              ${icon(this._data ? mdiChevronDown : mdiChevronRight)}${localize(this._data ? "hide_data" : "show_data")}
            </button>`
          : null,
      ],
    ];
    const data = this._data && record.data ? highlightJson(this._texts.data, (text) => this._text(text)) : undefined;
    return html`<section>
      <h4>${localize("technical")}</h4>
      <dl>
        ${rows
          .filter(([, value]) => value)
          .map(
            ([label, value]) =>
              html`<dt>${label}</dt>
                <dd>${value}</dd>`,
          )}
      </dl>
      ${data ? html`<pre class="json">${data}</pre>` : nothing}
    </section>`;
  }

  static override styles = [
    controlStyles,
    menuStyles,
    css`
      :host {
        display: block;
      }
      .card {
        --status-color: var(--secondary-text-color);
        display: flex;
        gap: 14px;
        padding: 12px 20px 8px;
        ${surface}
      }
      .card.open,
      .state.open {
        --status-color: var(--info-color);
      }
      .card.delivered,
      .card.answered,
      .state.delivered,
      .state.answered {
        --status-color: var(--success-color);
      }
      .card.failed,
      .state.failed {
        --status-color: var(--error-color);
      }
      .card.unconfirmed,
      .state.unconfirmed {
        --status-color: var(--warning-color);
      }
      .message a {
        color: var(--primary-color);
      }
      .message code {
        font-family: var(--ha-font-family-code);
        font-size: 0.9em;
        padding: 0 4px;
        border-radius: 4px;
        background: var(--secondary-background-color);
      }
      .status-note {
        margin: 6px 0 0;
        font-size: 0.85rem;
        color: var(--secondary-text-color);
      }
      .card.selectable {
        cursor: pointer;
        user-select: none;
      }
      .card.selected {
        border-color: var(--primary-color);
        background: color-mix(in srgb, var(--primary-color) 8%, var(--card-background-color));
      }
      .check {
        flex: none;
        margin-top: 2px;
        display: grid;
        place-items: center;
        width: 36px;
        height: 36px;
        color: var(--secondary-text-color);
      }
      .card.selected .check {
        color: var(--primary-color);
      }
      .check .icon {
        width: 26px;
        height: 26px;
      }
      .icon {
        width: 18px;
        height: 18px;
        fill: currentColor;
        flex: none;
      }
      .body {
        flex: 1;
        min-width: 0;
      }
      .meta {
        display: flex;
        align-items: flex-start;
        gap: 8px;
        padding-top: 4px;
        min-height: 32px;
      }
      .meta .chip {
        min-width: 0;
        min-height: 26px;
        font-size: 0.8125rem;
        color: var(--secondary-text-color);
      }
      .meta .chip > span {
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .who {
        flex: 1;
        min-width: 0;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 4px 8px;
      }
      .spoken {
        display: inline-flex;
        color: var(--secondary-text-color);
      }
      .stamp {
        display: flex;
        align-items: center;
        gap: 8px;
        min-height: 28px;
        margin-left: auto;
      }
      .content {
        margin-top: 10px;
        padding: 18px 0 16px;
        border-top: 1px solid var(--divider-color);
      }
      h3 {
        margin: 0;
        font-size: 1.375rem;
        font-weight: 600;
        line-height: 1.3;
        color: var(--primary-text-color);
        overflow-wrap: anywhere;
      }
      h3.untitled {
        font-size: 1rem;
        font-weight: 500;
        color: var(--secondary-text-color);
      }
      time {
        flex: none;
        font-size: 0.85rem;
        color: var(--secondary-text-color);
        font-variant-numeric: tabular-nums;
      }
      .status {
        flex: none;
        display: inline-flex;
        align-items: center;
        gap: 8px;
        height: 22px;
        padding: 0 8px;
        border-radius: 11px;
        background: color-mix(in srgb, var(--status-color) 14%, transparent);
      }
      .state {
        --status-color: var(--secondary-text-color);
        display: inline-flex;
        align-items: center;
        gap: 2px;
        font-size: 0.75rem;
        font-weight: 500;
        color: var(--status-color);
      }
      .state .icon,
      .chip.relation .icon {
        width: 16px;
        height: 16px;
      }
      /* The colour of the worst state the devices are in, as the card has it. */
      .state.by-device {
        --status-color: inherit;
      }
      .device-state {
        display: inline-flex;
        align-items: center;
        gap: 6px;
      }
      .device-state time {
        font-size: 0.8rem;
      }
      .card.highlighted {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      .link {
        display: inline-flex;
        align-items: baseline;
        gap: 4px;
        max-width: 100%;
        padding: 0;
        border: none;
        background: none;
        font: inherit;
        color: var(--primary-color);
        text-align: start;
        cursor: pointer;
      }
      .links {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: 8px;
      }
      .chip.relation {
        gap: 4px;
        text-align: start;
      }
      .message {
        margin: 10px 0 0;
        max-width: 75ch;
        color: var(--primary-text-color);
        font-size: 1.125rem;
        white-space: pre-wrap;
        overflow-wrap: anywhere;
        line-height: 1.55;
      }
      .message.formatted {
        white-space: normal;
      }
      .formatted :is(p, ul, ol, pre, blockquote, details, hr, .table) {
        margin: 0 0 10px;
      }
      .formatted :last-child {
        margin-bottom: 0;
      }
      .formatted .heading {
        font-weight: 500;
      }
      .formatted :is(ul, ol) {
        padding-inline-start: 1.5em;
      }
      .formatted ul {
        list-style: disc;
      }
      .formatted .table {
        overflow-x: auto;
      }
      .formatted table {
        border-collapse: collapse;
        font-size: 0.9375rem;
        line-height: 1.4;
        overflow-wrap: normal;
      }
      .formatted :is(th, td) {
        padding: 4px 8px;
        border: 1px solid var(--divider-color);
      }
      .formatted th {
        font-weight: 500;
      }
      .formatted img {
        max-width: 100%;
        border-radius: 8px;
        vertical-align: top;
      }
      .formatted summary {
        cursor: pointer;
      }
      .formatted details[open] > summary {
        margin-bottom: 6px;
      }
      .formatted pre {
        font-size: inherit;
      }
      .formatted pre code {
        padding: 0;
      }
      .formatted blockquote {
        padding-inline-start: 12px;
        border-inline-start: 4px solid var(--divider-color);
      }
      .formatted hr {
        border: 0;
        border-top: 1px solid var(--divider-color);
      }
      .message.clamp {
        display: -webkit-box;
        -webkit-line-clamp: 4;
        -webkit-box-orient: vertical;
        overflow: hidden;
      }
      .error {
        display: flex;
        gap: 6px;
        align-items: flex-start;
        margin: 8px 0 0;
        padding: 8px 10px;
        border-radius: 8px;
        color: var(--error-color);
        background: color-mix(in srgb, var(--error-color) 10%, transparent);
        overflow-wrap: anywhere;
      }
      .error.unconfirmed {
        color: var(--warning-color);
        background: color-mix(in srgb, var(--warning-color) 10%, transparent);
      }
      /* A note that is history once a tag ended the call: no warning any more. */
      .ended .error.unconfirmed {
        color: var(--secondary-text-color);
        background: var(--secondary-background-color);
      }
      .actions {
        display: grid;
        gap: 8px;
        margin-top: 12px;
      }
      .buttons {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
      }
      .button {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-radius: 8px;
        border: 1px solid var(--divider-color);
        color: var(--secondary-text-color);
        font-size: 0.85rem;
        overflow-wrap: anywhere;
      }
      .button.chosen {
        --answer-color: var(--success-color);
        border-color: var(--answer-color);
        color: var(--answer-color);
        background: color-mix(in srgb, var(--answer-color) 12%, transparent);
        font-weight: 500;
      }
      .button.chosen .icon {
        width: 16px;
        height: 16px;
      }
      .by {
        font-weight: 400;
        font-size: 0.8rem;
        color: var(--secondary-text-color);
      }
      .reply {
        display: flex;
        gap: 8px;
        align-items: flex-start;
        padding: 8px 10px;
        border-radius: 10px;
        background: var(--secondary-background-color);
      }
      .reply p {
        margin: 0;
        white-space: pre-wrap;
        overflow-wrap: anywhere;
      }
      .reply .by {
        display: block;
        margin-top: 2px;
      }
      .answers {
        display: grid;
        gap: 6px;
        margin: 0;
        padding: 0;
        list-style: none;
        font-size: 0.85rem;
      }
      .answers li {
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }
      .answers b {
        font-weight: 500;
      }
      .chip.tag {
        color: var(--secondary-text-color);
      }
      .media {
        display: flex;
        flex-direction: column;
        align-items: flex-start;
        gap: 6px;
        margin-top: 12px;
      }
      .preview,
      .player {
        display: block;
        position: relative;
        max-width: min(100%, 420px);
        box-sizing: border-box;
        padding: 0;
        overflow: hidden;
        ${surface}
        background: var(--secondary-background-color);
        font: inherit;
        cursor: zoom-in;
      }
      .viewer {
        max-width: min(96vw, 1400px);
        max-height: 94vh;
        padding: 0;
        overflow: hidden;
        ${surface}
        color: var(--primary-text-color);
      }
      .viewer::backdrop {
        backdrop-filter: var(--ha-dialog-scrim-backdrop-filter, var(--dialog-backdrop-filter, none));
        background-color: var(--mdc-dialog-scrim-color, none);
      }
      .viewer header {
        display: flex;
        align-items: center;
        gap: 4px;
        padding: 4px 4px 4px 16px;
      }
      .viewer-title {
        flex: 1;
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        font-weight: 500;
      }
      .viewer .icon-button {
        color: var(--secondary-text-color);
      }
      .viewer img {
        display: block;
        max-width: min(96vw, 1400px);
        max-height: calc(94vh - 48px);
        margin: 0 auto;
        object-fit: contain;
      }
      .preview img {
        display: block;
        max-width: 100%;
        max-height: 220px;
      }
      .preview.video,
      .player {
        width: min(100%, 392px);
        cursor: pointer;
      }
      .preview.video img,
      .preview.video video {
        width: 100%;
        aspect-ratio: 16 / 9;
        max-height: 220px;
        object-fit: contain;
      }
      .player {
        max-height: 320px;
        cursor: auto;
      }
      .play {
        position: absolute;
        top: 50%;
        left: 50%;
        display: grid;
        place-items: center;
        width: 52px;
        height: 52px;
        margin: -26px 0 0 -26px;
        border-radius: 50%;
        color: var(--text-primary-color);
        background: color-mix(in srgb, var(--primary-color) 85%, transparent);
      }
      .play .icon {
        width: 30px;
        height: 30px;
      }
      .caption {
        position: absolute;
        right: 0;
        bottom: 0;
        left: 0;
        padding: 4px 10px;
        overflow: hidden;
        font-size: 0.8rem;
        text-align: left;
        text-overflow: ellipsis;
        white-space: nowrap;
        color: var(--primary-text-color);
        background: color-mix(in srgb, var(--card-background-color) 75%, transparent);
      }
      .chip.media-link {
        border-radius: 6px;
        color: var(--primary-color);
      }
      .media-name {
        color: var(--secondary-text-color);
      }
      .chip {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        min-height: 28px;
        box-sizing: border-box;
        padding: 2px 10px;
        border-radius: 14px;
        border: 1px solid var(--divider-color);
        background: none;
        color: var(--primary-text-color);
        font: inherit;
        font-size: 0.85rem;
        text-decoration: none;
        max-width: 100%;
        overflow-wrap: anywhere;
      }
      .chip .icon,
      .chip ha-icon {
        color: var(--secondary-text-color);
      }
      ha-icon {
        --mdc-icon-size: 18px;
        display: inline-flex;
        flex: none;
      }
      .chip.origin {
        background: color-mix(in srgb, var(--primary-color) 8%, transparent);
        border-color: transparent;
      }
      a.chip.link:hover,
      button.chip:hover {
        border-color: var(--primary-color);
      }
      a.chip.link .icon:last-child {
        width: 14px;
        height: 14px;
        color: var(--primary-color);
      }
      button.chip {
        cursor: pointer;
      }
      .avatar {
        width: 24px;
        height: 24px;
        border-radius: 50%;
        object-fit: cover;
        flex: none;
      }
      .avatar.initials {
        display: grid;
        place-items: center;
        font-size: 0.7rem;
        font-weight: 600;
        color: var(--text-light-primary-color);
        background: var(--light-primary-color);
      }
      .muted {
        color: var(--secondary-text-color);
        font-size: 0.85rem;
      }
      .chip.muted {
        color: var(--secondary-text-color);
      }
      .details-area {
        padding: 6px 0 8px;
        border-top: 1px solid var(--divider-color);
      }
      .details-row {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 4px 14px;
        min-height: 32px;
      }
      .summary {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        font-size: 0.85rem;
        color: var(--secondary-text-color);
      }
      .summary.failed {
        color: var(--error-color);
      }
      .summary.unconfirmed {
        color: var(--warning-color);
      }
      .summary .icon {
        width: 16px;
        height: 16px;
      }
      .details {
        display: grid;
        gap: 14px;
        padding: 6px 0 4px;
      }
      h4 {
        margin: 0 0 6px;
        font-size: 0.75rem;
        font-weight: 500;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: var(--secondary-text-color);
      }
      ul {
        margin: 0;
        padding: 0;
        list-style: none;
      }
      .tree ul {
        margin-left: 9px;
      }
      .tree ul > li {
        position: relative;
        padding-left: 22px;
      }
      .tree ul > li::before {
        content: "";
        position: absolute;
        left: 0;
        top: 0;
        width: 14px;
        height: 17px;
        border-left: 1px solid var(--divider-color);
        border-bottom: 1px solid var(--divider-color);
        border-bottom-left-radius: 6px;
      }
      .tree ul > li:not(:last-child)::after {
        content: "";
        position: absolute;
        left: 0;
        top: 17px;
        bottom: 0;
        border-left: 1px solid var(--divider-color);
      }
      .node {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 4px 8px;
        min-height: 34px;
        font-size: 0.9rem;
      }
      .node > .icon {
        width: 16px;
        height: 16px;
        color: var(--secondary-text-color);
      }
      .device {
        color: var(--primary-text-color);
        overflow-wrap: anywhere;
      }
      .person {
        font-size: 0.85rem;
        color: var(--secondary-text-color);
      }
      .tree .error,
      .under .error {
        margin: 0 0 6px 24px;
        padding: 4px 8px;
        font-size: 0.85rem;
      }
      .under .error {
        margin-bottom: 0;
      }
      code,
      pre {
        font-family: var(--ha-font-family-code);
        font-size: 0.8rem;
      }
      dl {
        display: grid;
        grid-template-columns: max-content 1fr;
        gap: 4px 16px;
        margin: 0;
        font-size: 0.85rem;
      }
      dt {
        color: var(--secondary-text-color);
      }
      dd {
        margin: 0;
        min-width: 0;
        overflow-wrap: anywhere;
        color: var(--primary-text-color);
      }
      dd .link .icon {
        width: 16px;
        height: 16px;
      }
      .context {
        display: block;
        max-width: 26ch;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      pre {
        margin: 8px 0 0;
        padding: 8px 10px;
        border-radius: 8px;
        overflow-x: auto;
        white-space: pre-wrap;
        overflow-wrap: anywhere;
        color: var(--primary-text-color);
        background: var(--secondary-background-color);
      }
      .json-key {
        color: var(--primary-color);
      }
      .json-string {
        color: var(--success-color);
      }
      .json-number,
      .json-literal {
        color: var(--warning-color);
      }
      .json-punctuation {
        color: var(--secondary-text-color);
      }
      .more {
        display: flex;
        align-items: center;
        gap: 2px;
        padding: 4px 6px;
        border: none;
        border-radius: 6px;
        background: none;
        color: var(--secondary-text-color);
        font: inherit;
        font-size: 0.8rem;
        cursor: pointer;
      }
      .more:hover {
        color: var(--primary-color);
      }
      .veil {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        max-width: 100%;
        margin: 0;
        padding: 1px 8px;
        border: none;
        border-radius: 6px;
        font: inherit;
        line-height: 1.25;
        color: inherit;
        text-align: start;
        overflow-wrap: anywhere;
        vertical-align: baseline;
        background: color-mix(in srgb, var(--primary-text-color) 9%, transparent);
      }
      button.veil {
        cursor: pointer;
      }
      button.veil:hover {
        background: color-mix(in srgb, var(--primary-color) 18%, transparent);
      }
      button.veil:focus-visible {
        outline: 2px solid var(--primary-color);
      }
      .veil .icon {
        width: 0.95em;
        height: 0.95em;
        color: var(--primary-color);
      }
      .media-hidden {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        color: var(--secondary-text-color);
      }
      .footer {
        position: relative;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: flex-end;
        gap: 4px 8px;
        padding-top: 8px;
        border-top: 1px solid var(--divider-color);
      }
      .more.details {
        gap: 4px;
        padding-left: 0;
        font-size: 0.875rem;
        font-weight: 500;
        color: var(--primary-text-color);
      }
      .send,
      .confirm {
        --send-color: var(--primary-color);
        display: inline-flex;
        border-radius: 17px;
        color: var(--send-color);
        background: color-mix(in srgb, var(--send-color) 12%, transparent);
      }
      .send.failed,
      .confirm.failed {
        --send-color: var(--error-color);
      }
      .send > button {
        border-radius: 17px;
      }
      .send > button:not(:last-child) {
        border-radius: 17px 0 0 17px;
      }
      .send > button + button {
        border-radius: 0 17px 17px 0;
      }
      .send button,
      button.send {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        height: 34px;
        padding: 0 12px 0 14px;
        border: none;
        background: none;
        color: inherit;
        font: inherit;
        font-size: 0.875rem;
        font-weight: 500;
        cursor: pointer;
      }
      .send button:hover,
      button.send:hover {
        background: color-mix(in srgb, var(--send-color) 10%, transparent);
      }
      .send button[disabled] {
        opacity: 0.6;
        cursor: default;
      }
      .send.off {
        opacity: 0.5;
      }
      .send.off button {
        cursor: not-allowed;
      }
      .send.off button:hover {
        background: none;
      }
      .send .more-targets {
        padding: 0 8px;
        border-left: 1px solid color-mix(in srgb, var(--send-color) 30%, transparent);
      }
      .send .icon {
        width: 18px;
        height: 18px;
      }
      .confirm {
        flex: 1 1 100%;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 8px;
        padding: 8px 8px 8px 14px;
        border-radius: 12px;
        font-size: 0.9rem;
      }
      .confirm .primary-button {
        background: var(--send-color);
      }
      .confirm span {
        flex: 1;
        min-width: 180px;
      }
      .footer .menu {
        right: 0;
        top: calc(100% + 4px);
      }
      button:focus-visible,
      a:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: 2px;
      }
      @media (max-width: 600px) {
        .card {
          gap: 10px;
          padding: 10px 14px 8px;
        }
        .content {
          padding: 14px 0 16px;
        }
        h3 {
          font-size: 1.25rem;
        }
        .message {
          font-size: 1.0625rem;
        }
        .check {
          width: 30px;
          height: 30px;
        }
      }
    `,
  ];
}

if (!customElements.get("notification-journal-record")) {
  customElements.define("notification-journal-record", NotificationJournalRecord);
}
