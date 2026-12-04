// Room chat: history once, then live CHAT / CHAT_HIDDEN events from the state stream.
import { api } from "../core/api.js";
import { $, fmtAgo, h, paintColor, toastError } from "../core/dom.js";

const MAX_MESSAGES = 200;

// Pure reducer (unit-tested): fold a batch of chat events into the message map.
export function applyChatEvents(messages, events) {
  const next = new Map(messages);
  let added = 0;
  for (const e of events) {
    if (e.type === "CHAT" && e.payload?.id && !next.has(e.payload.id)) {
      next.set(e.payload.id, e.payload);
      added += 1;
    } else if (e.type === "CHAT_HIDDEN") {
      next.delete(e.payload?.message_id);
    }
  }
  const sorted = [...next.values()].sort((a, b) => a.id - b.id).slice(-MAX_MESSAGES);
  return { messages: new Map(sorted.map((m) => [m.id, m])), added };
}

export function vibeNote(message) {
  if (message.vibe === null || message.vibe === undefined) return null;
  return message.vibe_text
    ? `🎛 Auto-DJ noted: ${message.vibe_text}`
    : "🎛 Auto-DJ didn't catch a vibe — try a mood, genre or language, like “@dj more chill”.";
}

export function mountChat({ store, code, sync }) {
  const list = $("#chat-list");
  const empty = $("#chat-empty");
  const form = $("#chat-form");
  const input = $("#chat-input");
  const unread = $("#chat-unread");
  const tab = $("#ltab-chat");
  let messages = new Map();
  let unseen = 0;
  let primed = false;

  const isOpen = () => tab.getAttribute("aria-selected") === "true" && !document.hidden;

  function setUnread(n) {
    unseen = n;
    unread.textContent = n ? String(n > 99 ? "99+" : n) : "";
  }

  async function hide(message) {
    try {
      await api.del(`/api/rooms/${code}/chat/${message.id}/`);
      ({ messages } = applyChatEvents(messages, [{ type: "CHAT_HIDDEN", payload: { message_id: message.id } }]));
      render();
      sync.now();
    } catch (err) {
      toastError(err, { code });
    }
  }

  function render() {
    const me = store.get().me;
    const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 80;
    const nodes = [...messages.values()].map((m) => {
      const dot = h("span", { class: "avatar-dot", "aria-hidden": "true" });
      paintColor(dot, m.avatar_color);
      const mine = m.user_id === me?.user_id;
      const canHide = mine || me?.can?.moderate;
      const note = vibeNote(m);
      return h(
        "li",
        { class: `chat-msg${mine ? " mine" : ""}${m.vibe ? " to-dj" : ""}`, dataset: { id: m.id } },
        h(
          "div",
          { class: "chat-head" },
          dot,
          h("strong", {}, mine ? "You" : m.display_name),
          h("time", { class: "muted", datetime: new Date(m.at_ms).toISOString() }, fmtAgo(m.at_ms)),
          canHide && h("button", { class: "btn btn-icon chat-hide", type: "button", "aria-label": "Delete message", onclick: () => hide(m) }, "✕"),
        ),
        h("p", { class: "chat-body" }, m.body),
        note && h("p", { class: `chat-vibe${m.vibe_text ? "" : " miss"}` }, note),
      );
    });
    list.replaceChildren(...nodes);
    empty.hidden = messages.size > 0;
    if (nearBottom || !primed) list.scrollTop = list.scrollHeight;
  }

  function ingest(events, { countUnread }) {
    const me = store.get().me?.user_id;
    const result = applyChatEvents(messages, events);
    messages = result.messages;
    if (countUnread && !isOpen()) {
      const fromOthers = events.filter((e) => e.type === "CHAT" && e.actor_id !== me).length;
      if (fromOthers) setUnread(unseen + Math.min(fromOthers, result.added));
    }
    render();
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = input.value.trim();
    if (!body) return;
    input.disabled = true;
    try {
      const { data } = await api.post(`/api/rooms/${code}/chat/`, { body });
      input.value = "";
      ingest([{ type: "CHAT", actor_id: data.user_id, payload: data }], { countUnread: false });
      list.scrollTop = list.scrollHeight;
      sync.now();
    } catch (err) {
      toastError(err, { code });
    } finally {
      input.disabled = false;
      input.focus();
    }
  });

  tab.addEventListener("click", () => {
    setUnread(0);
    requestAnimationFrame(() => (list.scrollTop = list.scrollHeight));
  });

  store.subscribe(
    (s) => s.bursts,
    (events = []) => {
      const chatEvents = events.filter((e) => e.type === "CHAT" || e.type === "CHAT_HIDDEN");
      if (chatEvents.length) ingest(chatEvents, { countUnread: primed });
      primed = primed || store.get().version != null;
    },
  );
  store.subscribe((s) => s.me?.can?.moderate, render);

  api
    .get(`/api/rooms/${code}/chat/`)
    .then(({ data }) => ingest(data.results.map((m) => ({ type: "CHAT", actor_id: m.user_id, payload: m })), { countUnread: false }))
    .catch(() => {});
}
