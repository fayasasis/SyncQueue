// Now Playing card: metadata, chips, placeholder cover, server-clock progress, host transport.
import { api } from "../core/api.js";
import { $, announce, fmtTime, h, paintCover, toastError } from "../core/dom.js";
import { expectedSeconds } from "../player/drift.js";

const SOURCE_CHIP = {
  AUDIUS_STREAM: ["Full track", "chip-teal"],
  YOUTUBE: ["YouTube", "chip-accent"],
  ITUNES_PREVIEW: ["Preview (30s)", "chip-warn"],
};

export function mountNowPlaying({ store, clock, code, sync, confirm }) {
  const title = $("#np-title");
  const artist = $("#np-artist");
  const by = $("#np-by");
  const chips = $("#np-chips");
  const cover = $("#np-cover");
  const fill = $("#progress-fill");
  const pos = $("#t-pos");
  const dur = $("#t-dur");
  const progress = $("#progress");
  const hc = $("#host-controls");
  const playBtn = $("#hc-play");
  let lastItem = null;

  store.subscribe(
    (s) => s.playback,
    (pb) => {
      const track = pb?.track;
      if (!track) {
        title.textContent = pb?.state === "ENDED" ? "Room ended" : "Nothing playing";
        artist.textContent = "Search for a track or a vibe to get started.";
        by.textContent = "";
        chips.replaceChildren();
        paintCover(cover, { title: "SyncQueue", artist: "" });
      } else {
        title.textContent = track.title;
        artist.textContent = [track.artist, track.album].filter(Boolean).join(" · ");
        by.textContent = pb.is_ai_pick ? "🤖 Picked by Auto-DJ" : pb.added_by ? `Added by ${pb.added_by.display_name}` : "";
        const [label, cls] = SOURCE_CHIP[pb.source] ?? ["", ""];
        chips.replaceChildren(
          ...[
            label && h("span", { class: `chip ${cls}` }, label),
            pb.state === "PAUSED" && h("span", { class: "chip chip-warn" }, "Paused"),
            pb.is_ai_pick && h("span", { class: "chip chip-teal" }, "AI pick"),
            track.bpm && h("span", { class: "chip" }, `${track.bpm} BPM`),
          ].filter(Boolean),
        );
        paintCover(cover, track);
        if (lastItem !== pb.queue_item_id) announce(`Now playing ${track.title} by ${track.artist}`);
      }
      lastItem = pb?.queue_item_id ?? null;
      playBtn.textContent = pb?.state === "PLAYING" ? "⏸" : "▶";
      playBtn.setAttribute("aria-label", pb?.state === "PLAYING" ? "Pause" : "Play");
    },
    { immediate: true },
  );

  store.subscribe(
    (s) => s.me?.can?.playback,
    (canPlay) => {
      hc.hidden = !canPlay;
      progress.classList.toggle("seekable", Boolean(canPlay));
    },
    { immediate: true },
  );

  function frame() {
    const pb = store.get().playback;
    const duration = pb?.duration_ms ?? 0;
    const at = pb?.track ? Math.min(expectedSeconds(pb, clock.serverNow()) * 1000, duration || Infinity) : 0;
    fill.style.width = duration ? `${Math.min(100, (at / duration) * 100)}%` : "0%";
    pos.textContent = fmtTime(at);
    dur.textContent = fmtTime(duration);
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);

  async function control(body) {
    try {
      await api.post(`/api/rooms/${code}/playback/`, body);
      sync.now();
    } catch (err) {
      if (err.code === "STALE_TRACK") sync.now();
      else toastError(err, { code });
    }
  }

  playBtn.addEventListener("click", () => {
    const state = store.get().playback?.state;
    control({ action: state === "PLAYING" ? "pause" : "play" });
  });
  $("#hc-skip").addEventListener("click", () => {
    const id = store.get().playback?.queue_item_id;
    if (id) control({ action: "skip", queue_item_id: id });
  });
  $(".progress-track", progress).addEventListener("click", (event) => {
    const s = store.get();
    if (!s.me?.can?.playback || !s.playback?.duration_ms) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
    control({ action: "seek", position_ms: Math.round(ratio * s.playback.duration_ms) });
  });
  $("#hc-end").addEventListener("click", async () => {
    if (!(await confirm("End this room for everyone?", "Playback stops and the final recap is generated."))) return;
    try {
      await api.post(`/api/rooms/${code}/end/`);
      location.href = `/r/${code}/recap`;
    } catch (err) {
      toastError(err, { code });
    }
  });
}
