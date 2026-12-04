// Quorum skip bar (FR-4.4): "Skip votes: 3 / 4 needed • 60% quorum".
import { api } from "../core/api.js";
import { $, announce, toastError } from "../core/dom.js";

export function mountSkipBar({ store, code, sync }) {
  const text = $("#skip-text");
  const fill = $("#skip-fill");
  const btn = $("#skip-btn");
  let busy = false;

  function render() {
    const { skip, playback } = store.get();
    const playing = playback?.state === "PLAYING" && playback.queue_item_id;
    $("#skipbar").hidden = !playing;
    if (!skip) return;
    text.textContent = `Skip votes: ${skip.votes} / ${skip.needed} needed • ${skip.pct}% quorum`;
    fill.style.width = `${Math.min(100, (skip.votes / Math.max(1, skip.needed)) * 100)}%`;
    btn.setAttribute("aria-pressed", String(Boolean(skip.i_voted)));
    btn.textContent = skip.i_voted ? "Undo skip vote" : "Vote skip";
    btn.disabled = busy || !playing;
  }

  btn.addEventListener("click", async () => {
    const { skip, playback } = store.get();
    if (!playback?.queue_item_id) return;
    busy = true;
    render();
    try {
      const body = { queue_item_id: playback.queue_item_id };
      const { data } = skip?.i_voted
        ? await api.del(`/api/rooms/${code}/skip-vote/`, body)
        : await api.post(`/api/rooms/${code}/skip-vote/`, body);
      store.set({ skip: { ...store.get().skip, ...data } });
      if (data.advanced) announce("Skip passed — moving to the next track");
    } catch (err) {
      if (err.code !== "STALE_TRACK") toastError(err, { code });
    } finally {
      busy = false;
      sync.now();
      render();
    }
  });

  store.subscribe((s) => s.skip, render, { immediate: true });
  store.subscribe((s) => s.playback, render);
}
