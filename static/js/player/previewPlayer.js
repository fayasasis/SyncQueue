// Private preview (FR-2.1): plays locally while the room keeps going at 15 % underneath.
const PREVIEW_CAP_MS = 30_000;

export function createPreviewPlayer(syncPlayer) {
  const el = new Audio();
  el.preload = "none";
  let current = null;
  let stopTimer = null;
  const listeners = new Set();

  function notify() {
    listeners.forEach((cb) => cb(current));
  }

  async function play(track, rowEl) {
    stop(false);
    if (!track?.preview_url) return;
    current = { track, rowEl };
    rowEl?.classList.add("is-previewing");
    el.src = track.preview_url;
    el.currentTime = 0;
    syncPlayer.duck(0.15, 300);
    notify();
    try {
      await el.play();
    } catch {
      stop();
      return;
    }
    stopTimer = setTimeout(() => stop(), PREVIEW_CAP_MS);
  }

  function stop(restore = true) {
    clearTimeout(stopTimer);
    el.pause();
    current?.rowEl?.classList.remove("is-previewing");
    current = null;
    if (restore) syncPlayer.unduck(400);
    notify();
  }

  function toggle(track, rowEl) {
    if (current?.track?.id === track.id) stop();
    else play(track, rowEl);
  }

  el.addEventListener("ended", () => stop());
  el.addEventListener("error", () => stop());
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && current) stop();
  });

  return {
    play,
    stop,
    toggle,
    onChange: (cb) => listeners.add(cb),
    get current() {
      return current;
    },
  };
}
