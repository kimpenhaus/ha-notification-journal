import { css, html, LitElement, nothing, type TemplateResult } from "lit";
import { ref } from "lit/directives/ref.js";

import { icon, mdiBellOutline, mdiCellphone, mdiClose, mdiMagnify, mdiMicrophoneOutline, mdiSpeaker } from "./icons";
import { countText, type Localize } from "./localize";
import { spokenText } from "./media";
import { controlStyles } from "./styles";
import type { HassConnection, NotificationRecord } from "./types";
import { errorMessage, showWhenReady } from "./util";

/** What a notification can be sent to, as `notification_journal/targets` lists it. */
export interface Targets {
  notify_entity: Named[];
  /** Legacy notify actions; `broadcast` marks the Companion app's own action, which the dialog does not show. */
  notify_action: { service: string; name: string; companion: boolean; broadcast: boolean }[];
  engines: Named[];
  speak: Named[];
  announce: Named[];
  /** Whether the Companion app's actions get the notification's image, buttons and tag too. */
  same_medium: boolean;
  /** The keys of the targets the notification went to first. */
  original: string[];
  /** Of each group, the keys of the targets it sends to, groups among them. */
  members: Record<string, string[]>;
}

/** A recipient picked, with what it receives. */
interface Chosen {
  name: string;
  receives: string;
}

/** A target to pick, with what it receives and the icon of its kind. */
interface Option extends Chosen {
  key: string;
  path: string;
  original: boolean;
}

/** The targets to pick by key, and those a chosen group sends to. */
interface View {
  options: Map<string, Option>;
  reached: Set<string>;
}

interface Named {
  entity_id: string;
  name: string;
}

type Target =
  | { kind: "notify_entity"; entity_id: string }
  | { kind: "notify_action"; service: string }
  | { kind: "speak"; engine: string; entity_id: string }
  | { kind: "announce"; entity_id: string };

/** A dialog that sends a notification again to targets an administrator picks, after asking once more. */
export class NotificationJournalSend extends LitElement {
  static override properties = {
    record: { attribute: false },
    connection: { attribute: false },
    localize: { attribute: false },
    _targets: { state: true },
    _chosen: { state: true },
    _filter: { state: true },
    _engine: { state: true },
    _step: { state: true },
    _error: { state: true },
  };

  declare record: NotificationRecord;
  declare connection: HassConnection;
  declare localize: Localize;
  declare _targets: Targets | undefined;
  /** The chosen recipients by key. */
  declare _chosen: Map<string, Chosen>;
  declare _filter: string;
  declare _engine: string;
  declare _step: "choose" | "confirm" | "sending";
  declare _error: string | undefined;

  constructor() {
    super();
    this._chosen = new Map();
    this._engine = "";
    this._filter = "";
    this._step = "choose";
  }

  override connectedCallback(): void {
    super.connectedCallback();
    void this._load();
  }

  private async _load(): Promise<void> {
    try {
      const targets = await this.connection.sendMessagePromise<Targets>({
        type: "notification_journal/targets",
        record_id: this.record.id,
      });
      this._targets = targets;
      this._engine = targets.engines[0]?.entity_id ?? "";
    } catch (error) {
      this._error = this.localize("send_failed", { message: errorMessage(error) });
    }
  }

  private _target(key: string): Target {
    const [kind, id] = key.split(" ", 2) as [Target["kind"], string];
    if (kind === "notify_action") return { kind, service: id };
    if (kind === "speak") return { kind, engine: this._engine, entity_id: id };
    return { kind, entity_id: id };
  }

  override render(): TemplateResult {
    const localize = this.localize;
    const confirm = this._step !== "choose";
    const record = this.record;
    return html`<dialog ${ref(this._open)} @close=${this._closed} @cancel=${this._cancel}>
      <header>
        <h2>
          ${confirm ? countText(localize, this._chosen.size, "send_confirm_one", "send_confirm") : localize("send_to_title")}
        </h2>
        <button class="icon-button" title=${localize("close")} @click=${this._close}>
          ${icon(mdiClose, localize("close"))}
        </button>
      </header>
      <div class="preview">
        ${record.title ? html`<b>${record.title}</b>` : nothing}
        <span>${spokenText(record) ?? record.message}</span>
      </div>
      ${confirm ? this._confirm(localize) : this._choose(localize)}
      ${this._error ? html`<p class="error" role="alert">${this._error}</p>` : nothing}
    </dialog>`;
  }

  private _choose(localize: Localize): TemplateResult {
    const targets = this._targets;
    if (!targets) return html`<p class="hint">${localize("loading")}</p>`;
    const shown = targets.notify_action.filter((action) => !action.broadcast);
    const companion = shown.filter((action) => action.companion);
    const others = shown.filter((action) => !action.companion);
    const original = new Set(targets.original);
    const option = (key: string, name: string, receives: string, path: string): Option => ({
      key,
      name,
      receives,
      path,
      original: original.has(key),
    });
    const byAction = (actions: typeof companion, receives: string, path: string) =>
      actions.map((action) => option(`notify_action ${action.service}`, action.name, receives, path));
    const byEntity = (kind: string, entities: Named[], receives: string, path: string) =>
      entities.map((entity) => option(`${kind} ${entity.entity_id}`, entity.name, receives, path));
    const speakers = targets.engines.length ? targets.speak : [];
    const count = this._chosen.size;
    const filter = this._filter.trim().toLowerCase();
    const phones = localize(targets.same_medium ? "send_receives_all" : "send_receives_titled");
    const titled = localize("send_receives_titled");
    const spoken = localize("send_receives_spoken");
    const apps = byAction(companion, phones, mdiCellphone);
    const services = [
      ...byEntity("notify_entity", targets.notify_entity, titled, mdiBellOutline),
      ...byAction(others, titled, mdiBellOutline),
    ];
    const view: View = {
      options: new Map([...apps, ...services].map((each) => [each.key, each])),
      reached: new Set([...this._chosen.keys()].flatMap((key) => [...this._reached(key)])),
    };
    const sections = [
      this._section(localize("send_companion"), phones, apps, view, filter),
      this._section(localize("send_notify"), titled, services, view, filter),
      this._section(
        localize("send_speak"),
        spoken,
        byEntity("speak", speakers, spoken, mdiSpeaker),
        view,
        filter,
        targets.engines.length > 1
          ? html`<label class="engine"
              >${localize("send_engine")}
              <select @change=${(event: Event) => (this._engine = (event.target as HTMLSelectElement).value)}>
                ${targets.engines.map(
                  (engine) =>
                    html`<option value=${engine.entity_id} ?selected=${engine.entity_id === this._engine}>
                      ${engine.name}
                    </option>`,
                )}
              </select></label
            >`
          : nothing,
      ),
      this._section(
        localize("send_announce"),
        spoken,
        byEntity("announce", targets.announce, spoken, mdiMicrophoneOutline),
        view,
        filter,
      ),
    ];
    const empty = sections.every((section) => section === nothing);
    return html`
      <label class="search">
        ${icon(mdiMagnify)}
        <input
          type="search"
          placeholder=${localize("send_search")}
          aria-label=${localize("send_search")}
          .value=${this._filter}
          @input=${(event: Event) => (this._filter = (event.target as HTMLInputElement).value)}
          @keydown=${(event: KeyboardEvent) => {
            if (event.key !== "Escape" || !this._filter) return;
            event.preventDefault();
            event.stopPropagation();
            this._filter = "";
          }}
        />
      </label>
      <div class="sections">
        ${empty ? html`<p class="none">${localize(filter ? "send_none" : "send_no_targets")}</p>` : sections}
      </div>
      <footer>
        <span class="hint">
          ${count ? countText(localize, count, "send_chosen_one", "send_chosen") : localize("send_choose")}
        </span>
        <button class="text-button" @click=${this._close}>${localize("cancel")}</button>
        <button class="primary-button" ?disabled=${!count} @click=${() => (this._step = "confirm")}>
          ${localize("send_next")}
        </button>
      </footer>
    `;
  }

  private _section(
    title: string,
    receives: string,
    shown: Option[],
    view: View,
    filter: string,
    extra: TemplateResult | typeof nothing = nothing,
  ): TemplateResult | typeof nothing {
    const rows = shown.map((option) => this._row(option, view, filter, [], receives)).filter((row) => row !== nothing);
    if (!rows.length) return nothing;
    return html`<section role="group" aria-label=${title}>
      <div class="group-head"><span class="group-name">${title}</span><span>${receives}</span></div>
      ${extra} ${rows}
    </section>`;
  }

  /**
   * A target and, below it, the targets it sends to as a group, each with what it receives where that differs from
   * its section's `heading`. A target the search finds shows the targets it sends to; a chosen one stays in view, so
   * the search never hides where the notification goes.
   */
  private _row(
    option: Option,
    view: View,
    filter: string,
    groups: string[],
    heading: string,
  ): TemplateResult | typeof nothing {
    const found = !filter || option.name.toLowerCase().includes(filter) || this._chosen.has(option.key);
    const members = groups.includes(option.key) ? [] : (this._targets?.members[option.key] ?? []);
    const rows = members
      .flatMap((key) => view.options.get(key) ?? [])
      .map((each) => this._row(each, view, found ? "" : filter, [...groups, option.key], heading))
      .filter((row) => row !== nothing);
    if (!found && !rows.length) return nothing;
    const chosen = this._chosen.has(option.key);
    // Chosen through a group, a target is not chosen on its own as well, or it would receive the notification twice.
    const reached = view.reached.has(option.key) && !chosen;
    return html`<label class="option ${chosen ? "checked" : ""} ${reached ? "reached" : ""}">
        <input
          type="checkbox"
          .checked=${chosen || reached}
          ?disabled=${reached}
          @change=${(event: Event) => this._toggle(option, (event.target as HTMLInputElement).checked)}
        />
        <span class="kind">${icon(option.path)}</span>
        <span class="name"
          >${option.name}${
            option.receives === heading ? nothing : html`<span class="receives-hint">${option.receives}</span>`
          }</span
        >
        ${option.original ? html`<span class="original">${this.localize("send_original")}</span>` : nothing}
      </label>
      ${rows.length ? html`<div class="members" role="group" aria-label=${option.name}>${rows}</div>` : nothing}`;
  }

  /** Every target a group sends to, those of the groups among them too, itself if they send to it again. */
  private _reached(group: string): Set<string> {
    const members = this._targets?.members ?? {};
    const found = new Set<string>();
    const pending = [...(members[group] ?? [])];
    for (let key = pending.pop(); key !== undefined; key = pending.pop()) {
      if (found.has(key)) continue;
      found.add(key);
      pending.push(...(members[key] ?? []));
    }
    return found;
  }

  private _confirm(localize: Localize): TemplateResult {
    const sending = this._step === "sending";
    const count = this._chosen.size;
    return html`
      <ul class="chosen">
        ${[...this._chosen].map(
          ([key, { name, receives }]) =>
            html`<li>
              <span>${name}</span>
              <span class="receives"
                >${key.startsWith("speak ") ? `${receives} · ${this._engineName()}` : receives}</span
              >
            </li>`,
        )}
      </ul>
      <footer>
        <span class="hint">${localize("send_each")}</span>
        <button class="text-button" ?disabled=${sending} @click=${this._back}>${localize("back")}</button>
        <button class="primary-button" ?disabled=${sending} @click=${this._send}>
          ${sending ? localize("resending") : countText(localize, count, "send_now_one", "send_now")}
        </button>
      </footer>
    `;
  }

  private readonly _back = (): void => {
    this._error = undefined;
    this._step = "choose";
  };

  private _engineName(): string {
    return this._targets?.engines.find((engine) => engine.entity_id === this._engine)?.name ?? "";
  }

  /** Chooses a target or no longer; a group chosen replaces the targets it sends to, chosen on their own before. */
  private _toggle({ key, name, receives }: Option, on: boolean): void {
    const next = new Map(this._chosen);
    if (on) {
      for (const member of this._reached(key)) next.delete(member);
      next.set(key, { name, receives });
    } else next.delete(key);
    this._chosen = next;
  }

  private readonly _send = async (): Promise<void> => {
    this._step = "sending";
    this._error = undefined;
    const chosen = [...this._chosen];
    try {
      const { errors } = await this.connection.sendMessagePromise<{ errors: (string | null)[] }>({
        type: "notification_journal/send",
        record_id: this.record.id,
        targets: chosen.map(([key]) => this._target(key)),
      });
      const failed = chosen.flatMap((entry, index) => (errors[index] ? [{ entry, error: errors[index] }] : []));
      if (!failed.length) {
        this._finish(countText(this.localize, chosen.length, "sent_to_one", "sent_to"));
        return;
      }
      this._chosen = new Map(failed.map(({ entry }) => entry));
      const message = failed.map(({ entry: [, { name }], error }) => `${name}: ${error}`);
      this._error = this.localize("send_failed", { message: message.join("; ") });
      this._step = "confirm";
    } catch (error) {
      this._error = this.localize("send_failed", { message: errorMessage(error) });
      this._step = "confirm";
    }
  };

  private _dialog: HTMLDialogElement | undefined;

  private readonly _open = (element: Element | undefined): void => {
    if (element instanceof HTMLDialogElement) {
      this._dialog = element;
      showWhenReady(this, element);
    }
  };

  private readonly _cancel = (event: Event): void => {
    if (this._step === "sending") event.preventDefault();
  };

  private readonly _close = (): void => {
    if (this._step !== "sending") this._finish(undefined);
  };

  /** A dialog closed while sending opens again, so its result is not lost. */
  private readonly _closed = (): void => {
    if (this._step === "sending" && this._dialog) showWhenReady(this, this._dialog);
    else this._finish(undefined);
  };

  private _finish(notice: string | undefined): void {
    this.dispatchEvent(new CustomEvent("send-done", { detail: { notice }, bubbles: true, composed: true }));
  }

  static override styles = [
    controlStyles,
    css`
      dialog {
        width: min(520px, calc(100vw - 32px));
        max-height: calc(100vh - 64px);
        box-sizing: border-box;
        padding: 16px 20px;
        border: none;
        border-radius: var(--ha-dialog-border-radius, 24px);
        background: var(--card-background-color);
        color: var(--primary-text-color);
        font-family: var(--ha-font-family-body);
      }
      dialog::backdrop {
        backdrop-filter: var(--ha-dialog-scrim-backdrop-filter, var(--dialog-backdrop-filter, none));
        background-color: var(--mdc-dialog-scrim-color, none);
      }
      header {
        display: flex;
        align-items: center;
        gap: 4px;
      }
      h2 {
        flex: 1;
        margin: 0;
        font-size: 1.25rem;
        font-weight: 400;
      }
      .preview {
        display: flex;
        flex-direction: column;
        gap: 2px;
        margin: 12px 0;
        padding: 10px 14px;
        border-radius: 12px;
        background: var(--secondary-background-color);
        font-size: 0.875rem;
        overflow-wrap: anywhere;
      }
      .preview span {
        color: var(--secondary-text-color);
      }
      .search {
        height: 40px;
        padding: 0 14px;
        border-radius: 20px;
      }
      .search .icon {
        width: 20px;
        height: 20px;
      }
      .search input {
        font-size: 0.9375rem;
      }
      .sections {
        display: grid;
        gap: 4px;
        margin-top: 4px;
      }
      .group-head {
        display: flex;
        align-items: baseline;
        justify-content: space-between;
        gap: 12px;
        margin: 12px 4px 4px;
        font-size: 0.8rem;
        color: var(--secondary-text-color);
      }
      .group-name {
        font-weight: 500;
        letter-spacing: 0.04em;
        text-transform: uppercase;
      }
      .group-head span:last-child {
        text-align: right;
      }
      .option {
        display: flex;
        align-items: center;
        gap: 12px;
        min-height: 44px;
        padding: 0 8px;
        border-radius: 10px;
        font-size: 0.9375rem;
        cursor: pointer;
      }
      .option:not(.reached):hover {
        background: color-mix(in srgb, currentColor 5%, transparent);
      }
      .option.checked {
        background: color-mix(in srgb, var(--primary-color) 12%, transparent);
      }
      .option.reached {
        cursor: default;
        color: var(--secondary-text-color);
      }
      .option.reached input,
      .option.reached .kind {
        opacity: 0.5;
      }
      .receives-hint {
        display: block;
        font-size: 0.8rem;
        color: var(--secondary-text-color);
      }
      .members {
        margin-inline-start: 28px;
      }
      .option input {
        width: 18px;
        height: 18px;
        margin: 0;
        accent-color: var(--primary-color);
      }
      .kind {
        display: grid;
        place-items: center;
        flex: none;
        width: 30px;
        height: 30px;
        border-radius: 50%;
        color: var(--primary-color);
        background: color-mix(in srgb, var(--primary-color) 14%, transparent);
      }
      .kind .icon {
        width: 17px;
        height: 17px;
      }
      .name {
        flex: 1;
        min-width: 0;
        overflow-wrap: anywhere;
      }
      .original {
        flex: none;
        padding: 2px 8px;
        border-radius: 6px;
        font-size: 0.72rem;
        font-weight: 500;
        color: var(--primary-color);
        background: color-mix(in srgb, var(--primary-color) 14%, transparent);
      }
      .engine {
        display: flex;
        align-items: center;
        gap: 8px;
        margin: 0 8px 4px;
        font-size: 0.85rem;
        color: var(--secondary-text-color);
      }
      footer {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
        margin-top: 16px;
        padding-top: 12px;
        border-top: 1px solid var(--divider-color);
      }
      footer .hint {
        flex: 1;
        min-width: 140px;
        font-size: 0.85rem;
      }
      .hint {
        color: var(--secondary-text-color);
      }
      .none {
        margin: 16px 4px;
        color: var(--secondary-text-color);
      }
      .chosen {
        margin: 0;
        padding: 0;
        list-style: none;
      }
      .chosen li {
        display: flex;
        justify-content: space-between;
        gap: 12px;
        padding: 12px 4px;
        border-bottom: 1px solid var(--divider-color);
      }
      .receives {
        color: var(--secondary-text-color);
        font-size: 0.85rem;
        text-align: right;
      }
      .error {
        margin: 12px 0 0;
        color: var(--error-color);
        font-size: 0.875rem;
      }
    `,
  ];
}

if (!customElements.get("notification-journal-send")) {
  customElements.define("notification-journal-send", NotificationJournalSend);
}
