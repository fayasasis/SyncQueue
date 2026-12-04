// Live reactions: tap to send, everyone sees the burst; counts come from the room snapshot.
import { api } from "../core/api.js";
import { $, $$, h, toastError } from "../core/dom.js";

export const EMOJI = { FIRE: "🔥", LOVE: "❤️", DANCE: "💃", CHILL: "😌", WOW: "🤯" };
const MAX_BUBBLES = 24;
const FRESH_MS = 8000;

// Pure helper (unit-tested): which REACTION events should animate for this client.
export function burstsToShow(events, { seen, me, serverNow, freshMs = FRESH_MS }) {
  return events.filter(
    (e) =>
      e.type === "REACTION" &&
      !seen.has(e.id) &&
      e.actor_id !== me &&
      EMOJI[e.payload?.emoji] &&
      serverNow - e.at_ms <= freshMs,
  );
}

export function mountReactions({ store, clock, code, sync }) {
  const bar = $("#reactions");
  const layer = $("#burst");
  const buttons = $$(".react-btn", bar);
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const mine = new Map(); // queue_item_id → Set(emoji)
  const seen = new Set();
  let primed = false;
  let override = null; // counts from our own POST until the next snapshot arrives

  function bubble(emoji) {
    if (layer.childElementCount >= MAX_BUBBLES) return;
    if (reduceMotion.matches) {
      const btn = bar.querySelector(`[data-emoji="${emoji}"]`);
      btn?.classList.remove("pulse");
      void btn?.offsetWidth; // restart the pulse
      btn?.classList.add("pulse");
      return;
    }
    const el = h("span", { class: "bubble" }, EMOJI[emoji]);
    el.style.setProperty("--x", `${8 + Math.random() * 84}%`);
    el.style.setProperty("--drift", `${Math.round((Math.random() - 0.5) * 80)}px`);
    el.style.setProperty("--scale", (0.9 + Math.random() * 0.7).toFixed(2));
    el.addEventListener("animationend", () => el.remove(), { once: true });
    layer.append(el);
  }

  function render() {
    const { playback, me } = store.get();
    const live = Boolean(playback?.track) && ["PLAYING", "PAUSED"].includes(playback.state);
    const counts =
      override && override.id === playback?.queue_item_id ? override.counts : (playback?.reactions ?? {});
    const sent = mine.get(playback?.queue_item_id) ?? new Set();
    bar.hidden = !live;
    for (const btn of buttons) {
      const emoji = btn.dataset.emoji;
      const n = counts[emoji] ?? 0;
      $(".react-count", btn).textContent = n ? String(n) : "";
      btn.setAttribute("aria-pressed", String(sent.has(emoji)));
      btn.disabled = !live || !me;
    }
  }

  async function send(emoji) {
    const id = store.get().playback?.queue_item_id;
    if (!id) return;
    bubble(emoji);
    if (!mine.has(id)) mine.set(id, new Set());
    mine.get(id).add(emoji);
    render();
    try {
      const { data } = await api.post(`/api/rooms/${code}/reactions/`, { queue_item_id: id, emoji });
      override = { id: data.queue_item_id, counts: data.counts };
      render();
    } catch (err) {
      if (err.code === "STALE_TRACK") sync.now();
      else if (err.code !== "THROTTLED") toastError(err, { code });
    }
  }

  buttons.forEach((btn) => btn.addEventListener("click", () => send(btn.dataset.emoji)));

  store.subscribe(
    (s) => s.bursts,
    (events = []) => {
      const me = store.get().me?.user_id;
      if (primed) {
        for (const e of burstsToShow(events, { seen, me, serverNow: clock.serverNow() })) bubble(e.payload.emoji);
      }
      for (const e of events) {
        seen.add(e.id);
        if (e.type === "REACTION" && e.actor_id === me) {
          const id = e.payload?.queue_item_id;
          if (!mine.has(id)) mine.set(id, new Set());
          mine.get(id).add(e.payload?.emoji);
        }
      }
      // The first snapshot replays history; never animate it.
      primed = primed || store.get().version != null;
    },
    { immediate: true },
  );
  store.subscribe(
    (s) => s.playback,
    () => {
      override = null;
      render();
    },
    { immediate: true },
  );
  store.subscribe((s) => s.me?.user_id, render);
}
