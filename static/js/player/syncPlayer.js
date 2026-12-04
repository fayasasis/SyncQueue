// Server-authoritative playback (FR-3.2/3.3, §7.3): every client plays the same second.
import { Html5Adapter } from "./adapters/html5Adapter.js";
import { decide, ewma, expectedSeconds } from "./drift.js";

const TICK_MS = 500;
const PRELOAD_BEFORE_END_MS = 15_000;
const CROSSFADE_MS = 300;
const UNLOCK_KEY = "syncq:audio-unlocked";
// After a (re)start, buffering leaves the element ~1-2 s behind; rate nudging would take ~50 s
// to close that, so allow precise seeks for a short window instead (late joiners, resyncs).
const ALIGN_WINDOW_MS = 4000;
const ALIGN_THRESHOLD_S = 0.25;
const VOLUME_KEY = "syncq:volume";

export function createSyncPlayer({ store, clock, onNeedsUnlock, onStatus, youtubeFactory }) {
  let ctx = null;
  let bus = null;
  let analyser = null;
  let masterGain = null;
  let active = new Html5Adapter({ label: "A" });
  let standby = new Html5Adapter({ label: "B" });
  let youtube = null;
  let current = null; // { itemId, source, url, ytId }
  let unlocked = false;
  let userVolume = Number(localStorage.getItem(VOLUME_KEY) ?? 0.8);
  let duckLevel = 1;
  let lastSeekAt = -Infinity;
  let seekStartedAt = null;
  let seekComp = 0.15;
  let lastDecision = null;
  let alignUntil = 0;
  let timer = null;

  const masterValue = () => Math.min(1, Math.max(0, userVolume * duckLevel));

  function ensureGraph() {
    if (ctx) return;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    ctx = new Ctx();
    masterGain = ctx.createGain();
    masterGain.gain.value = masterValue();
    analyser = ctx.createAnalyser();
    analyser.fftSize = 128;
    masterGain.connect(analyser).connect(ctx.destination);
    bus = { ctx, input: masterGain };
    for (const adapter of [active, standby]) adapter.attach(bus);
  }

  function applyMaster(rampMs = 0) {
    const value = masterValue();
    if (masterGain && ctx) {
      const t = ctx.currentTime;
      masterGain.gain.cancelScheduledValues(t);
      masterGain.gain.setValueAtTime(masterGain.gain.value, t);
      masterGain.gain.linearRampToValueAtTime(value, t + rampMs / 1000);
    }
    for (const adapter of [active, standby]) adapter.setElementMaster(ctx ? 1 : value);
    if (youtube) youtube.setVolume(value);
  }

  for (const adapter of [active, standby]) wireAdapter(adapter);

  function wireAdapter(adapter) {
    adapter.on("seeked", () => {
      if (seekStartedAt !== null) {
        seekComp = Math.min(1, ewma(seekComp, (performance.now() - seekStartedAt) / 1000));
        seekStartedAt = null;
      }
    });
    adapter.on("fallback", () => onStatus?.({ visualizer: "synthetic" }));
    adapter.on("error", () => onStatus?.({ error: "media" }));
  }

  async function unlock() {
    ensureGraph();
    try {
      await ctx?.resume();
    } catch {
      /* ignore */
    }
    unlocked = true;
    sessionStorage.setItem(UNLOCK_KEY, "1");
    sync(store.get().playback, { force: true });
  }

  function playbackAdapter() {
    return current?.source === "YOUTUBE" ? youtube : active;
  }

  function srcFor(pb) {
    return pb.source === "YOUTUBE" ? pb.youtube_video_id : pb.url;
  }

  async function startItem(pb) {
    const expected = expectedSeconds(pb, clock.serverNow());
    const src = srcFor(pb);
    if (pb.source === "YOUTUBE") {
      active.stop();
      youtube = youtube ?? (await youtubeFactory?.());
      if (!youtube) return;
      youtube.setVolume(masterValue());
      youtube.load(src, expected);
    } else {
      youtube?.stop();
      if (standby.src === src) {
        // Preloaded: crossfade from the old element to the standby element.
        const previous = active;
        active = standby;
        standby = previous;
        active.seekTo(expected);
        active.setGain(0);
        active.setGain(1, CROSSFADE_MS);
        previous.setGain(0, CROSSFADE_MS);
        setTimeout(() => previous.stop(), CROSSFADE_MS + 50);
      } else {
        active.setGain(1);
        active.load(src, expected);
      }
    }
    current = { itemId: pb.queue_item_id, source: pb.source, src };
    realign();
  }

  async function sync(pb, { force = false } = {}) {
    if (!pb || pb.state === "IDLE" || pb.state === "ENDED" || !pb.queue_item_id) {
      stopAll();
      return;
    }
    if (!srcFor(pb)) return;
    if (force || current?.itemId !== pb.queue_item_id) await startItem(pb);
    const adapter = playbackAdapter();
    if (!adapter) return;
    if (pb.state === "PAUSED") {
      adapter.pause();
      adapter.seekTo(expectedSeconds(pb, clock.serverNow()));
      return;
    }
    if (!unlocked) {
      onNeedsUnlock?.(true);
      return;
    }
    onNeedsUnlock?.(false);
    if (adapter.paused) {
      adapter.seekTo(expectedSeconds(pb, clock.serverNow()));
      alignUntil = performance.now() + ALIGN_WINDOW_MS;
      adapter.play()?.catch?.(() => onNeedsUnlock?.(true));
    }
  }

  function realign() {
    alignUntil = performance.now() + ALIGN_WINDOW_MS;
  }

  function stopAll() {
    active.stop();
    standby.stop();
    youtube?.stop();
    current = null;
  }

  function tick() {
    const { playback: pb, queue } = store.get();
    const adapter = playbackAdapter();
    if (pb?.state === "PLAYING" && adapter && unlocked && current?.itemId === pb.queue_item_id) {
      const now = clock.serverNow();
      const expected = expectedSeconds(pb, now);
      const actual = adapter.getCurrentTime();
      const aligning = performance.now() < alignUntil && adapter.supportsRate;
      const decision =
        aligning && Math.abs(actual - expected) > ALIGN_THRESHOLD_S && performance.now() - lastSeekAt > 800
          ? { action: "seek", to: expected + seekComp, drift: actual - expected }
          : decide({
              expected,
              actual,
              supportsRate: adapter.supportsRate,
              lastSeekAt,
              now: performance.now(),
              seekComp,
            });
      if (decision.action === "seek") {
        lastSeekAt = performance.now();
        seekStartedAt = performance.now();
        adapter.seekTo(decision.to);
      } else if (decision.action === "rate" && adapter.supportsRate) {
        adapter.setRate(decision.rate);
      }
      lastDecision = { ...decision, expected, actual: adapter.getCurrentTime() };
      preloadNext(pb, queue, now);
    }
    onStatus?.({ debug: debugInfo() });
  }

  function preloadNext(pb, queue, now) {
    if (!pb.duration_ms || current?.source === "YOUTUBE") return;
    const remaining = pb.started_at_ms + pb.duration_ms - now;
    const next = queue?.[0]?.track;
    if (remaining < PRELOAD_BEFORE_END_MS && next?.has_full_stream && next.preview_url) {
      if (standby.src !== next.preview_url) {
        standby.setGain(0);
        standby.load(next.preview_url, 0);
      }
    }
  }

  function debugInfo() {
    return {
      offset_ms: Math.round(clock.offset()),
      best_rtt_ms: clock.bestRtt() === null ? null : Math.round(clock.bestRtt()),
      drift_s: lastDecision ? Number(lastDecision.drift.toFixed(3)) : null,
      action: lastDecision?.action ?? null,
      rate: active.el?.playbackRate ?? 1,
      seek_comp_s: Number(seekComp.toFixed(3)),
      adapter: current?.source ?? "none",
      audio_mode: active.mode,
    };
  }

  store.subscribe((s) => s.playback, (pb) => sync(pb));
  timer = setInterval(tick, TICK_MS);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      realign(); // hard resync after the tab was backgrounded
      sync(store.get().playback, { force: false });
    }
  });

  if (sessionStorage.getItem(UNLOCK_KEY)) {
    // A gesture unlocked audio earlier in this tab. Trust it only if the context really runs;
    // otherwise routing through a suspended context would play silently.
    ensureGraph();
    ctx
      ?.resume()
      .then(() => {
        if (ctx.state === "running") {
          unlocked = true;
          sync(store.get().playback, { force: true });
        }
      })
      .catch(() => {});
  }

  return {
    unlock,
    sync,
    duck(level = 0.15, ms = 300) {
      duckLevel = level;
      applyMaster(ms);
    },
    unduck(ms = 400) {
      duckLevel = 1;
      applyMaster(ms);
    },
    setUserVolume(value) {
      userVolume = Math.min(1, Math.max(0, value));
      localStorage.setItem(VOLUME_KEY, String(userVolume));
      applyMaster(80);
    },
    get userVolume() {
      return userVolume;
    },
    get analyser() {
      return active.mode === "webaudio" && current?.source !== "YOUTUBE" ? analyser : null;
    },
    get isPlaying() {
      const adapter = playbackAdapter();
      return Boolean(adapter && !adapter.paused && store.get().playback?.state === "PLAYING");
    },
    get unlocked() {
      return unlocked;
    },
    destroy() {
      clearInterval(timer);
      stopAll();
    },
  };
}
