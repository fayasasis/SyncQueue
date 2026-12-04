// Adaptive versioned polling of GET /state/ (ADR-02): 1 s near track end or during a skip
// vote, 2 s normally, 6 s when hidden; exponential backoff on errors; hard resync on focus.
import { api } from "../core/api.js";
import { mergeEvents } from "../core/store.js";

export const SEED_SAMPLES = 3;
// Events with their own UI (reactions, chat). Kept out of the 100-event activity history so a
// burst of taps or messages never pushes real activity out; delivered per poll as ``bursts``.
export const BURST_TYPES = new Set(["REACTION", "CHAT", "CHAT_HIDDEN"]);

export function splitEvents(events = []) {
  const bursts = [];
  const rest = [];
  for (const e of events) (BURST_TYPES.has(e.type) ? bursts : rest).push(e);
  return { bursts, rest };
}

export function nextInterval(state, serverNow, hidden) {
  if (hidden) return 6000;
  if (state.skip?.votes > 0) return 1000;
  const pb = state.playback;
  if (pb?.state === "PLAYING" && pb.duration_ms && pb.started_at_ms + pb.duration_ms - serverNow < 5000) {
    return 1000;
  }
  return 2000;
}

export function backoff(failures) {
  return Math.min(2000 * 2 ** (failures - 1), 8000);
}

export function startRoomSync({ code, store, clock, onError, onFatal }) {
  let version = null;
  let lastEventId = null;
  let timer = null;
  let failures = 0;
  let stopped = false;
  let inFlight = null;

  function apply(data) {
    const prev = store.get();
    version = data.version;
    lastEventId = data.last_event_id ?? lastEventId;
    const { bursts, rest } = splitEvents(data.events);
    const events = mergeEvents(prev.events, rest);
    if (data.changed) {
      store.set({ ...data, events, bursts, connection: "ok" });
    } else {
      store.set({
        version: data.version,
        skip: data.skip,
        active_listeners: data.active_listeners,
        events,
        bursts,
        connection: "ok",
      });
    }
  }

  async function tick({ once = false } = {}) {
    clearTimeout(timer);
    inFlight?.abort();
    const controller = new AbortController();
    inFlight = controller;
    const params = new URLSearchParams();
    if (version !== null) params.set("v", version);
    if (lastEventId !== null) params.set("e", lastEventId);
    try {
      const { data, rtt } = await api.get(`/api/rooms/${code}/state/?${params}`, {
        signal: controller.signal,
      });
      clock.addSample(data.server_now_ms, rtt);
      apply(data);
      failures = 0;
    } catch (err) {
      if (err.name === "AbortError") return;
      if (["NOT_A_MEMBER", "NOT_FOUND"].includes(err.code)) {
        stop();
        onFatal?.(err);
        return;
      }
      failures += 1;
      store.set({ connection: "reconnecting" });
      onError?.(err);
    } finally {
      if (inFlight === controller) inFlight = null;
    }
    if (!stopped && !once) {
      const delay = failures
        ? backoff(failures)
        : nextInterval(store.get(), clock.serverNow(), document.hidden);
      timer = setTimeout(tick, delay);
    }
  }

  function now() {
    if (!stopped) tick();
  }

  function onVisibility() {
    if (!document.hidden) {
      version = null; // force a full snapshot → hard resync of the player
      now();
    }
  }

  function stop() {
    stopped = true;
    clearTimeout(timer);
    inFlight?.abort();
    document.removeEventListener("visibilitychange", onVisibility);
  }

  document.addEventListener("visibilitychange", onVisibility);

  return {
    async start() {
      stopped = false;
      for (let i = 0; i < SEED_SAMPLES; i++) await tick({ once: true }); // seed the clock
      if (!stopped) tick();
    },
    now,
    stop,
  };
}
