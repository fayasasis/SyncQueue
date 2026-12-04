// Shared track row (drawer, crates): preview / add / in-queue state.
import { $, clone, fmtTime, paintCover } from "../core/dom.js";

export function trackRow(track, { preview, onAdd, inQueue = false }) {
  const row = clone("track-row-tpl");
  row.dataset.trackId = track.id;
  $(".t-title", row).textContent = track.title;
  $(".t-sub", row).textContent = [track.artist, track.has_full_stream ? null : "Preview"].filter(Boolean).join(" · ");
  $(".t-dur", row).textContent = track.duration_ms ? fmtTime(track.duration_ms) : "";
  paintCover($(".t-cover", row), track);
  const previewBtn = $(".t-preview", row);
  previewBtn.setAttribute("aria-label", `Preview ${track.title}`);
  if (!track.preview_url) previewBtn.disabled = true;
  previewBtn.addEventListener("click", () => preview.toggle(track, row));
  const addBtn = $(".t-add", row);
  setInQueue(row, inQueue);
  addBtn.addEventListener("click", () => !row.classList.contains("in-queue") && onAdd(track, row));
  return row;
}

export function setInQueue(row, inQueue) {
  const addBtn = $(".t-add", row);
  const title = $(".t-title", row).textContent;
  row.classList.toggle("in-queue", inQueue);
  addBtn.textContent = inQueue ? "✓" : "＋";
  addBtn.setAttribute("aria-label", inQueue ? `${title} is in the queue` : `Add ${title} to queue`);
  addBtn.setAttribute("aria-disabled", String(inQueue));
}

export function queuedTrackIds(state) {
  const ids = new Set((state.queue ?? []).map((q) => q.track.id));
  if (state.playback?.track) ids.add(state.playback.track.id);
  return ids;
}
