import { api, ensureCsrf } from "../core/api.js";
import { createClock } from "../core/clock.js";
import { $, $$, pageData, toast, toastError } from "../core/dom.js";
import { createStore } from "../core/store.js";
import { createPreviewPlayer } from "../player/previewPlayer.js";
import { createSyncPlayer } from "../player/syncPlayer.js";
import { createVisualizer } from "../player/visualizer.js";
import { mountActivity } from "../room/activityView.js";
import { mountChat } from "../room/chat.js";
import { mountCrates } from "../room/cratesView.js";
import { mountMembers } from "../room/membersView.js";
import { mountNowPlaying } from "../room/nowPlaying.js";
import { mountQueue } from "../room/queueView.js";
import { mountReactions } from "../room/reactions.js";
import { startRoomSync } from "../room/roomSync.js";
import { mountSettings } from "../room/settingsDialog.js";
import { mountSkipBar } from "../room/skipBar.js";
import { createDrawer } from "../search/playlistDrawer.js";
import { mountSearch } from "../search/searchController.js";
import { setInQueue } from "../search/trackRow.js";

const { code, display_code: displayCode } = pageData();
const debug = new URLSearchParams(location.search).has("debug");
const store = createStore({ events: [], queue: [], members: [], crates: [], connection: "ok" });
const clock = createClock();

function confirmDialog(title, text) {
  const dialog = $("#confirm-dialog");
  $("#confirm-title").textContent = title;
  $("#confirm-text").textContent = text ?? "";
  dialog.showModal();
  return new Promise((resolve) => dialog.addEventListener("close", () => resolve(dialog.returnValue === "ok"), { once: true }));
}

async function showJoinCard() {
  $("#join-card").hidden = false;
  $("#studio").hidden = true;
  try {
    const { data } = await api.get(`/api/rooms/${code}/`);
    $("#join-meta").textContent = `${data.name} · ${data.active_count} listening · hosted by ${data.host.display_name}`;
    if (data.state === "ENDED") {
      $("#join-meta").textContent = `${data.name} has ended.`;
      $("#join-btn").textContent = "See recap";
      $("#join-btn").addEventListener("click", () => (location.href = `/r/${code}/recap`), { once: true });
      return;
    }
  } catch (err) {
    $("#join-meta").textContent = err.code === "NOT_FOUND" ? `No room with code ${displayCode}.` : "Couldn't load this room.";
    $("#join-btn").hidden = true;
    return;
  }
  $("#join-btn").addEventListener(
    "click",
    async () => {
      try {
        await ensureCsrf();
        await api.post(`/api/rooms/${code}/join/`);
        enterStudio();
      } catch (err) {
        toastError(err, { code });
      }
    },
    { once: true },
  );
}

let started = false;
async function enterStudio() {
  if (started) return;
  started = true;
  $("#join-card").hidden = true;
  $("#studio").hidden = false;
  const sync = startRoomSync({
    code,
    store,
    clock,
    onFatal: (err) => {
      started = false;
      if (err.code === "NOT_A_MEMBER") showJoinCard();
      else toastError(err, { code });
    },
  });
  const player = createSyncPlayer({
    store,
    clock,
    youtubeFactory: async () => {
      const { createYoutubeAdapter } = await import("../player/adapters/youtubeAdapter.js");
      return createYoutubeAdapter($("#yt-host"));
    },
    onNeedsUnlock: (needed) => ($("#unlock").hidden = !needed),
    onStatus: (status) => {
      if (status.visualizer) visualizer.setMode(status.visualizer);
      if (debug && status.debug) {
        $("#debug").hidden = false;
        $("#debug").textContent = Object.entries(status.debug).map(([k, v]) => `${k}: ${v}`).join("\n");
      }
    },
  });
  const visualizer = createVisualizer($("#visualizer"), {
    getAnalyser: () => player.analyser,
    getBpm: () => store.get().playback?.track?.bpm,
    isPlaying: () => player.isPlaying,
  });
  $("#unlock-btn").addEventListener("click", async () => {
    await player.unlock();
    $("#unlock").hidden = true;
  });
  const volume = $("#volume");
  volume.value = String(Math.round(player.userVolume * 100));
  volume.addEventListener("input", () => player.setUserVolume(Number(volume.value) / 100));

  const ctx = { store, clock, code, sync, confirm: confirmDialog };
  mountNowPlaying(ctx);
  mountHeader(sync);
  mountFeatures(ctx, player);
  window.syncq = { store, clock, player, sync }; // handy for debugging in the console
  await sync.start();
  return { sync, player };
}

function mountHeader(sync) {
  store.subscribe((s) => s.room?.name, (name) => {
    $("#room-name").textContent = name ?? "Room";
    document.title = `${name ?? displayCode} · SyncQueue`;
  });
  store.subscribe((s) => s.active_listeners, (n) => ($("#room-listeners").textContent = `${n ?? 0} listening`));
  store.subscribe((s) => s.connection, (c) => ($("#conn-banner").hidden = c !== "reconnecting"));
  store.subscribe((s) => s.room?.state, (state) => {
    if (state === "ENDED") {
      toast("The host ended this room.", { action: { label: "See recap", href: `/r/${code}/recap` }, timeout: 10_000 });
      sync.stop();
    }
  });
  $("#share-btn").addEventListener("click", async () => {
    const url = `${location.origin}/r/${code}`;
    try {
      if (navigator.share) await navigator.share({ title: "Join my SyncQueue room", text: `Room ${displayCode}`, url });
      else {
        await navigator.clipboard.writeText(url);
        toast(`Invite link copied — code ${displayCode}`, { kind: "success" });
      }
    } catch {
      toast(`Share this code: ${displayCode}`);
    }
  });
  $("#leave-btn").addEventListener("click", async () => {
    try {
      await api.post(`/api/rooms/${code}/leave/`);
      location.href = "/lobby";
    } catch (err) {
      toastError(err, { code });
    }
  });
  $$(".mobile-tabs button").forEach((btn) =>
    btn.addEventListener("click", () => {
      $$(".mobile-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
      const target = btn.dataset.panel;
      $("#panel-left").classList.toggle("open", target === "panel-left");
      $("#panel-queue").classList.toggle("mobile-hidden", target === "panel-people");
      $("#panel-people").classList.toggle("mobile-hidden", target === "panel-queue");
      if (btn.dataset.leftTab) document.getElementById(`ltab-${btn.dataset.leftTab}`)?.click();
    }),
  );
}

export const roomContext = { store, clock, code, confirm: confirmDialog };

(async () => {
  await ensureCsrf();
  try {
    const { data } = await api.get(`/api/rooms/${code}/`);
    if (data.my_role) await enterStudio();
    else await showJoinCard();
  } catch (err) {
    if (err.code === "NOT_FOUND") await showJoinCard();
    else toastError(err, { code });
  }
})();


function mountFeatures(ctx, player) {
  const preview = createPreviewPlayer(player);
  const drawer = createDrawer({ ...ctx, preview });
  mountSearch({
    onSearch: (q) => drawer.search(q),
    onOpenPlaylist: (id, label) => drawer.openPlaylist(id, label),
    onOpenTrack: (id) => drawer.openTrack(id),
  });
  async function addTrack(track, row) {
    try {
      await api.post(`/api/rooms/${code}/queue/`, { track_id: track.id });
      setInQueue(row, true);
      toast(`Queued “${track.title}”`, { kind: "success" });
      ctx.sync.now();
    } catch (err) {
      toastError(err, { code });
    }
  }
  mountCrates({ ...ctx, preview, addTrack });
  mountActivity(ctx);
  mountQueue(ctx);
  mountSkipBar(ctx);
  mountReactions(ctx);
  mountChat(ctx);
  mountMembers(ctx);
  mountSettings(ctx);
  mountLeftTabs();
}

function mountLeftTabs() {
  const tabs = $$("#panel-left [role=tab]");
  tabs.forEach((tab) =>
    tab.addEventListener("click", () => {
      tabs.forEach((t) => {
        const selected = t === tab;
        t.setAttribute("aria-selected", String(selected));
        document.getElementById(t.getAttribute("aria-controls")).hidden = !selected;
      });
    }),
  );
}
