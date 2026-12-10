import { css, html, LitElement, nothing, type PropertyValues, type TemplateResult } from "lit";
import { ref } from "lit/directives/ref.js";

import { channelLabel, type Clock, dateTimeText, dayKey, initials, shortDateTimeText, timeText } from "./format";
import {
  icon,
  mdiAccountGroupOutline,
  mdiAccountMultipleOutline,
  mdiAccountOutline,
  mdiAlertCircleOutline,
  mdiBellCheckOutline,
  mdiBellOutline,
  mdiBullhornOutline,
  mdiCellphone,
  mdiChatOutline,
  mdiCheck,
  mdiCheckAll,
  mdiCheckboxBlankCircleOutline,
  mdiCheckCircle,
  mdiChevronDown,
  mdiClose,
  mdiCloseCircleOutline,
  mdiHelpCircleOutline,
  mdiHomeAssistant,
  mdiImageOffOutline,
  mdiMessageReplyTextOutline,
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
import { countText, type Localize } from "./localize";
import { followInternal, inline } from "./markdown";
import {
  appData,
  fileName,
  loadable,
  type Media,
  notificationMedia,
  notificationTag,
  type Signer,
  spokenText,
} from "./media";
import { focusMenu, menu } from "./menu";
import { controlStyles, menuStyles, surface } from "./styles";
import { errorMessage, showWhenReady } from "./util";
import type { Answer, Call, NotificationRecord, Origin, OriginKind, Recipient, Status } from "./types";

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
  channel: mdiCellphone,
  speaker: mdiSpeaker,
  chat: mdiChatOutline,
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

/** The states of a device, best first: one reached by several calls has the best of theirs. */
const DEVICE_RANK = ["sent", "unconfirmed", "replaced", "withdrawn", "failed"] as const;

/** How a call ended on its device: failed, else what a tag did there, else unconfirmed or sent. */
function callState(call: Call): (typeof DEVICE_RANK)[number] {
  if (callFailed(call)) return "failed";
  return call.ended ?? (call.unconfirmed ? "unconfirmed" : "sent");
}

/** The state of each device a group reached, by channel: one reached by several calls has the best of theirs. */
function deviceStates(record: NotificationRecord): (typeof DEVICE_RANK)[number][] {
  const states = new Map<string, (typeof DEVICE_RANK)[number]>();
  for (const call of members(record)) {
    const state = callState(call);
    const best = states.get(call.channel) ?? state;
    states.set(call.channel, DEVICE_RANK.indexOf(best) < DEVICE_RANK.indexOf(state) ? best : state);
  }
  return [...states.values()];
}

/** The states the devices of a mixed group are in, each with how many devices are in it. */
function memberStates(record: NotificationRecord): [State, number][] {
  const states = deviceStates(record);
  return DEVICE_RANK.map((state): [State, number] => [state, states.filter((other) => other === state).length]).filter(
    ([, count]) => count,
  );
}

/** A status as icons, with its words for the tooltip and screen readers. */
function statusPill(label: string, icons: TemplateResult | TemplateResult[]): TemplateResult {
  return html`<span class="status" role="img" aria-label=${label} title=${label}>${icons}</span>`;
}

function stateIcon(state: State, count?: number): TemplateResult {
  // A status that a newer version sends to a panel still open has no icon here.
  return html`<span class="state ${state}"
    >${icon(STATUS_ICONS[state] ?? mdiHelpCircleOutline)}${count ?? nothing}</span
  >`;
}

/** Whether it counts as failed: it failed, or a device of its mixed group did. */
function failed(record: NotificationRecord): boolean {
  return record.counts_as === "failed";
}

function errorLine(text: string, extra = ""): TemplateResult {
  return html`<p class="error ${extra}">${icon(STATUS_ICONS.failed)}${text}</p>`;
}

/** In place of the error of a push the push server did not confirm in time; the error itself shows on hover. */
function unconfirmedLine(text: string, error: string, extra = ""): TemplateResult {
  return html`<p class="error unconfirmed ${extra}" title=${error}>${icon(STATUS_ICONS.unconfirmed)}${text}</p>`;
}

/** The line for an error: the error itself, or the note for a push the push server did not confirm in time. */
function errorOf(
  error: string | null | undefined,
  unconfirmed: boolean | undefined,
  note: string,
  extra = "",
): TemplateResult | typeof nothing {
  if (!error) return nothing;
  return unconfirmed ? unconfirmedLine(note, error, extra) : errorLine(error, extra);
}

/** Whether a call failed for sure: an error that is no unconfirmed push. */
export function callFailed(call: Call): boolean {
  return Boolean(call.error) && !call.unconfirmed;
}

export function recipientChip(recipient: Recipient): TemplateResult {
  let avatar: TemplateResult;
  if (recipient.kind === "person") {
    avatar = personAvatar(recipient.name, recipient.picture);
  } else {
    avatar = html`<span class="avatar device">${icon(DEVICE_ICONS[recipient.kind] ?? mdiBellOutline)}</span>`;
  }
  return html`<span class="chip recipient ${recipient.kind}" title=${recipient.id}>${avatar}${recipient.name}</span>`;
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
    _calls: { state: true },
    _playing: { state: true },
    _viewing: { state: true },
    _failed: { state: true },
    _sources: { state: true },
    sign: { attribute: false },
    resend: { attribute: false },
    sendTo: { attribute: false },
    _resend: { state: true },
    _sendMenu: { state: true },
    _confirming: { state: true },
    selectable: { type: Boolean },
    selected: { type: Boolean },
  };

  declare record: NotificationRecord;
  declare localize: Localize;
  declare clock: Clock;
  declare admin: boolean;
  declare userNames: Map<string, string>;
  declare originIcons: Map<string, string>;
  declare showDate: boolean;
  declare _details: boolean;
  declare _calls: boolean;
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
  declare _resend: "sending" | "sent" | { error: string } | undefined;
  declare _sendMenu: boolean;
  declare _confirming: boolean;
  private _found: Media = {};
  private _frame: Element | undefined;
  declare selectable: boolean;
  declare selected: boolean;

  constructor() {
    super();
    this.admin = false;
    this.userNames = new Map();
    this.originIcons = new Map();
    this.showDate = false;
    this._details = false;
    this._calls = false;
    this._playing = false;
    this._viewing = false;
    this._failed = new Set();
    this._sources = new Map();
    this.selectable = false;
    this.selected = false;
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
    // A button tapped makes it answered, whatever its devices' states; a failed device still counts.
    const answered = record.answers.length > 0;
    const shown: Shown = open ? "open" : answered ? "answered" : record.status;
    // An answer shows it arrived, so the notes that it may not have are left out.
    return html`
      <article
        class="card ${shown} ${shown === "mixed" ? (record.counts_as ?? "") : ""} ${this.selectable ? "selectable" : ""} ${this.selected ? "selected" : ""}"
        @click=${this._clicked}
      >
        ${
          this.selectable
            ? html`<div
                class="check"
                role="checkbox"
                aria-checked=${this.selected ? "true" : "false"}
                aria-label=${title}
              >
                ${icon(this.selected ? mdiCheckCircle : mdiCheckboxBlankCircleOutline)}
              </div>`
            : nothing
        }
        <div class="body">
          <div class="meta">
            <span class="who">
              ${this._origin()} ${this._route()}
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
            <h3 class=${record.title ? "" : "untitled"}>${title}</h3>
            ${this._message()} ${this._statusNote(statusText)}
            ${record.unconfirmed && answered ? nothing : errorOf(record.error, record.unconfirmed, localize("unconfirmed_note"))}
            ${!record.error || record.unconfirmed ? this._failedCalls(answered) : nothing}
            ${record.resent_from ? statusNote(this.localize("resent_note")) : nothing} ${this._sentAgain()}
            ${this._media()} ${this._buttons()} ${this._calls ? this._innerCalls() : nothing}
            ${this._details ? this._detailList() : nothing}
          </div>
          <div class="footer">
            ${this._tag()}
            <button
              class="more details ${this._details ? "open" : ""}"
              aria-expanded=${this._details ? "true" : "false"}
              @click=${() => (this._details = !this._details)}
            >
              ${localize(this._details ? "hide_details" : "show_details")}${icon(mdiChevronDown)}
            </button>
            ${this._send()}
          </div>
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
    if (!image && !video && !audio) return nothing;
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

  private _tag(): TemplateResult | typeof nothing {
    const tag = notificationTag(this.record);
    if (!tag) return nothing;
    // While selecting, a tap anywhere on the card selects it; the tag does not filter then.
    if (this.selectable) return html`<span class="chip tag">${icon(mdiTagOutline)}${tag}</span>`;
    return html`<button
      class="chip tag"
      title=${this.localize("filter_by_tag")}
      @click=${() =>
        this.dispatchEvent(new CustomEvent("notification-tag", { detail: { tag }, bubbles: true, composed: true }))}
    >
      ${icon(mdiTagOutline)}${tag}
    </button>`;
  }

  private _clicked(event: MouseEvent): void {
    if (!this.selectable) return;
    const interactive = event
      .composedPath()
      .some((target) => target instanceof Element && target.matches("a, button, video, input, select, textarea"));
    if (interactive) return;
    this.dispatchEvent(
      new CustomEvent("notification-select", { detail: { id: this.record.id }, bubbles: true, composed: true }),
    );
  }

  /** The status as icons: one, or for a mixed group one for each state its members are in, with how many are. */
  private _status(shown: Shown): TemplateResult {
    const localize = this.localize;
    if (shown !== "mixed") return statusPill(localize(`status_${shown}`), stateIcon(shown));
    const states = memberStates(this.record);
    if (!states.length) return statusPill(localize("status_mixed"), stateIcon("failed"));
    const counts = states.map(([state, count]) =>
      localize("status_count", { status: localize(`status_${state}`), count }),
    );
    return statusPill(
      `${localize("status_mixed")} (${counts.join(", ")})`,
      states.map(([state, count]) => stateIcon(state, count)),
    );
  }

  private _statusNote(statusText: string): TemplateResult | typeof nothing {
    const record = this.record;
    // A mixed notification changed on some of its devices only: the note would name the wrong status.
    if (!record.status_time || record.status === "mixed") return nothing;
    const time = shortDateTimeText(this.clock, record.status_time);
    const name = record.status_by ? this._originName(record.status_by) : undefined;
    const values = { status: statusText, time, name: name ?? "" };
    const text = this.localize(name ? "status_note_by" : "status_note", values);
    return statusNote(text);
  }

  private _message(): TemplateResult | typeof nothing {
    const record = this.record;
    if (!record.message) return nothing;
    const content = record.source === BELL ? inline(record.message) : (spokenText(record) ?? record.message);
    return html`<p class="message ${this._details ? "" : "clamp"}">${content}</p>`;
  }

  private _buttons(): TemplateResult | typeof nothing {
    const record = this.record;
    const buttons = offeredButtons(record);
    if (!buttons.length) return nothing;
    const answers = record.answers;
    const single = answers.length === 1 ? answers[0] : undefined;
    return html`<div class="actions">
      <div class="buttons">
        ${buttons.map((button) => {
          const chosen = answers.filter((answer) => answer.action === button.action);
          if (!chosen.length) return html`<span class="button">${button.title}</span>`;
          const by = single ? `${this._answerer(single).name}, ${this._answerTime(single)}` : String(chosen.length);
          return html`<span class="button chosen"
            >${icon(mdiCheck)}${button.title}<span class="by">· ${by}</span></span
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

  private _answerTime(answer: Answer): string {
    const sameDay = dayKey(this.clock, answer.time) === dayKey(this.clock, this.record.time);
    return sameDay ? timeText(this.clock, answer.time) : shortDateTimeText(this.clock, answer.time);
  }

  private _reply(answer: Answer): TemplateResult {
    const who = this._answerer(answer);
    return html`<div class="reply">
      ${personAvatar(who.name, who.picture)}
      <p>${answer.reply_text}<span class="by">${who.name}, ${this._answerTime(answer)}</span></p>
    </div>`;
  }

  private _answerRow(answer: Answer, buttons: Button[]): TemplateResult {
    const who = this._answerer(answer);
    const title = buttons.find((button) => button.action === answer.action)?.title ?? answer.action;
    return html`<li>
      ${personAvatar(who.name, who.picture)}
      <span>${who.name}: <b>${title}</b>${answer.reply_text ? html` „${answer.reply_text}“` : nothing}</span>
      <span class="by">${this._answerTime(answer)}</span>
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

  private _route(): TemplateResult {
    const record = this.record;
    if (!record.group) {
      if (record.recipients.length) {
        return html`${record.recipients.map((recipient) =>
          recipient.kind === "everyone"
            ? html`<span class="chip recipient everyone" title=${this.localize("everyone_hint")}
                ><span class="avatar device">${icon(mdiAccountMultipleOutline)}</span>${this.localize("everyone")}</span
              >`
            : recipientChip(recipient),
        )}`;
      }
      return html`<span class="chip route" title=${this.localize("channel")}
        >${icon(mdiBellOutline)}${channelLabel(record.channel)}</span
      >`;
    }
    const count = record.inner_calls.length;
    return html`<button
      class="chip route group ${this._calls ? "open" : ""}"
      aria-expanded=${this._calls ? "true" : "false"}
      aria-controls="calls"
      title=${countText(this.localize, count, "inner_calls_one", "inner_calls")}
      @click=${() => (this._calls = !this._calls)}
    >
      ${icon(mdiAccountGroupOutline)}${channelLabel(record.group)}<span class="count">${count}</span>${icon(
        mdiChevronDown,
      )}
    </button>`;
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
    if (this.selectable) return nothing;
    if (!this.resend || record.source !== "notify") {
      return this.sendTo
        ? html`<button class="send" @click=${() => this.sendTo!(record)}>
            ${icon(mdiSendOutline)}${localize("send_to")}
          </button>`
        : nothing;
    }
    const again = failed(record);
    const tone = again ? "failed" : "";
    const sending = this._resend === "sending";
    let question = localize("confirm_send_again");
    let hint: string | undefined;
    if (again) {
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
        <button ?disabled=${sending} @click=${this._ask}>
          ${icon(mdiReplay)}${localize(sending ? "resending" : again ? "resend" : "send_again")}
        </button>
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

  private _failedCalls(answered: boolean): TemplateResult | typeof nothing {
    const record = this.record;
    if (!["failed", "mixed", "unconfirmed"].includes(record.status)) return nothing;
    const states = deviceStates(record);
    const total = states.length;
    const count = states.filter((state) => state === "failed").length;
    const unsure = answered ? 0 : states.filter((state) => state === "unconfirmed").length;
    const errors = members(record).filter((call) => call.unconfirmed);
    return html`${count ? errorLine(this.localize("failed_calls", { count, total })) : nothing}
    ${
      unsure
        ? unconfirmedLine(
            this.localize("unconfirmed_calls", { count: unsure, total }),
            errors.map((call) => call.error).join("\n"),
          )
        : nothing
    }`;
  }

  private _innerCalls(): TemplateResult {
    const calls = this.record.inner_calls;
    return html`<section class="calls" id="calls">
      <h4>${countText(this.localize, calls.length, "inner_calls_one", "inner_calls")}</h4>
      <ul>
        ${calls.map(
          (call) =>
            html`<li>
              <span class="call-channel">${icon(mdiCellphone)}${channelLabel(call.channel)}</span>
              <span class="chips"
                >${call.recipients.filter((recipient) => recipient.id !== call.channel).map(recipientChip)}</span
              >
              ${errorOf(call.error, call.unconfirmed, this.localize("unconfirmed_note"), "call-error")}
            </li>`,
        )}
      </ul>
    </section>`;
  }

  private _detailList(): TemplateResult {
    const record = this.record;
    const localize = this.localize;
    const rows: [string, unknown][] = [
      [localize("time"), dateTimeText(this.clock, record.time)],
      [localize("source"), record.source],
      [localize("channel"), record.channel],
      [localize("group"), record.group],
      [localize("notification_id"), record.source_ref ? html`<code>${record.source_ref}</code>` : null],
      [localize("context"), html`<code>${record.context_id}</code>`],
      [localize("recorded"), record.origin.imported ? localize("imported") : null],
    ];
    return html`<section class="details">
      <dl>
        ${rows
          .filter(([, value]) => value)
          .map(
            ([label, value]) =>
              html`<dt>${label}</dt>
                <dd>${value}</dd>`,
          )}
      </dl>
      ${
        record.data
          ? html`<h4>${localize("data")}</h4>
              <pre>${JSON.stringify(record.data, null, 2)}</pre>`
          : nothing
      }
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
      .card.mixed,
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
      .meta .chip.recipient,
      .meta .chip.route:not(.group) {
        padding-left: 0;
        border-color: transparent;
        background: none;
      }
      .meta .chip > span {
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }
      .meta .avatar {
        width: 20px;
        height: 20px;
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
        padding: 18px 0 20px;
        border-block: 1px solid var(--divider-color);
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
      .state .icon {
        width: 16px;
        height: 16px;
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
      .message.clamp {
        display: -webkit-box;
        -webkit-line-clamp: 4;
        -webkit-box-orient: vertical;
        overflow: hidden;
      }
      .error.call-error {
        flex-basis: 100%;
        margin: 2px 0 0;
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
      .chips {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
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
      button.chip .icon:last-child {
        transition: transform 0.15s;
      }
      button.chip.open .icon:last-child {
        transform: rotate(180deg);
      }
      .count {
        min-width: 18px;
        padding: 0 5px;
        box-sizing: border-box;
        border-radius: 9px;
        font-size: 0.75rem;
        text-align: center;
        color: var(--text-primary-color);
        background: var(--primary-color);
      }
      .recipient {
        padding-left: 2px;
        border-color: transparent;
        background: var(--secondary-background-color);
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
      .avatar.device {
        display: grid;
        place-items: center;
        background: var(--card-background-color);
      }
      .avatar.device .icon {
        width: 15px;
        height: 15px;
      }
      .muted {
        color: var(--secondary-text-color);
        font-size: 0.85rem;
      }
      .chip.muted {
        color: var(--secondary-text-color);
      }
      section {
        margin-top: 12px;
        padding: 10px 12px;
        border-radius: 8px;
        background: var(--secondary-background-color);
      }
      h4 {
        margin: 0 0 6px;
        font-size: 0.78rem;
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
      li {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 4px 10px;
        padding: 6px 0;
      }
      li + li {
        border-top: 1px solid var(--divider-color);
      }
      li .recipient {
        background: var(--card-background-color);
      }
      .call-channel {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        font-size: 0.85rem;
        color: var(--secondary-text-color);
        overflow-wrap: anywhere;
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
        overflow-wrap: anywhere;
        color: var(--primary-text-color);
      }
      code,
      pre {
        font-family: var(--ha-font-family-code);
        font-size: 0.8rem;
      }
      .details h4 {
        margin-top: 12px;
      }
      pre {
        margin: 0;
        padding: 8px 10px;
        border-radius: 6px;
        overflow-x: auto;
        color: var(--primary-text-color);
        background: var(--card-background-color);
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
      .more .icon {
        transition: transform 0.15s;
      }
      .more.open .icon {
        transform: rotate(180deg);
      }
      .footer {
        position: relative;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 4px 8px;
        padding-top: 8px;
      }
      .more.details {
        margin-left: auto;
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
