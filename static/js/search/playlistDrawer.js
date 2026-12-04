// Smart-search result drawer (FR-1.2, FR-2.2): browse, preview, add, Queue All.
import { api } from "../core/api.js";
import { $, h, toast, toastError } from "../core/dom.js";
import { humanError } from "../core/errors.js";
import { queuedTrackIds, setInQueue, trackRow } from "./trackRow.js";

const INTENT_LABEL = { EXACT: "Exact match", ENTITY: "Artist & facets", SCENE: "✨ Scene" };
const REASON_COPY = {
  CAP_REACHED: "over your limit",
  DUPLICATE: "already queued",
  NOT_PLAYABLE: "not playable",
  NOT_FOUND: "unavailable",
};

export function createDrawer({ store, code, preview, sync }) {
  const root = $("#drawer");
  let current = null; // { searchCacheId, tracks }

  function skeleton(q) {
    const scene = q.trim().split(/\s+/).length >= 4;
    root.setAttribute("aria-busy", "true");
    root.replaceChildren(
      h("p", { class: "muted" }, scene ? "✨ Translating your scene…" : "Searching…"),
      ...Array.from({ length: 5 }, () => h("div", { class: "skeleton", "aria-hidden": "true" })),
    );
  }

  async function addOne(track, row) {
    try {
      await api.post(`/api/rooms/${code}/queue/`, { track_id: track.id });
      setInQueue(row, true);
      toast(`Queued “${track.title}”`, { kind: "success" });
      sync.now();
    } catch (err) {
      if (err.code === "DUPLICATE_IN_QUEUE") setInQueue(row, true);
      toastError(err, { code });
    }
  }

  async function queueAll() {
    if (!current?.searchCacheId) return;
    try {
      const { data } = await api.post(`/api/rooms/${code}/queue/`, { search_cache_id: current.searchCacheId });
      const reasons = {};
      data.rejected.forEach((r) => (reasons[r.reason] = (reasons[r.reason] ?? 0) + 1));
      const detail = Object.entries(reasons)
        .map(([r, n]) => `${n} ${REASON_COPY[r] ?? r.toLowerCase()}`)
        .join(", ");
      toast(`Added ${data.accepted.length} of ${current.tracks.length}${detail ? ` — ${detail}` : ""}.`, {
        kind: data.accepted.length ? "success" : "info",
      });
      sync.now();
    } catch (err) {
      toastError(err, { code });
    }
  }

  function capHint(total) {
    const s = store.get();
    if (s.me?.can?.moderate) return `Queue All adds up to ${total} (Co-DJs skip the cap).`;
    const cap = s.me?.cap ?? 5;
    const room = Math.max(0, cap - (s.me?.my_active_count ?? 0));
    return room >= total ? `Queue All adds ${total}.` : `${room} of ${total} will be added (limit ${cap}).`;
  }

  function render({ title, chips = [], tracks, searchCacheId = null, fixes = [], warnings = [] }) {
    current = { searchCacheId, tracks };
    root.setAttribute("aria-busy", "false");
    const queued = queuedTrackIds(store.get());
    const head = h(
      "header",
      { class: "drawer-head" },
      h("h3", {}, title),
      h("div", { class: "chips" }, ...chips.map(([label, cls]) => h("span", { class: `chip ${cls ?? ""}` }, label))),
      fixes.length ? h("p", { class: "muted" }, `Showing results for ${fixes.map((f) => f[1]).join(", ")}`) : null,
      warnings.includes("UPSTREAM_DEGRADED") ? h("p", { class: "muted" }, "Some music sources were slow — showing what we found.") : null,
    );
    if (!tracks.length) {
      root.replaceChildren(head, h("p", { class: "empty muted" }, "No playable tracks found — try another vibe."));
      return;
    }
    const actions =
      searchCacheId &&
      h(
        "div",
        { class: "row" },
        h("button", { class: "btn btn-primary", type: "button", onclick: queueAll }, `Queue All (${tracks.length})`),
        h("small", { class: "muted" }, capHint(tracks.length)),
      );
    const list = h(
      "ul",
      { class: "track-list" },
      tracks.map((t) => trackRow(t, { preview, onAdd: addOne, inQueue: queued.has(t.id) })),
    );
    root.replaceChildren(head, actions, list);
  }

  async function search(q) {
    preview.stop();
    skeleton(q);
    try {
      const { data } = await api.post("/api/catalog/search/", { q, room_code: code });
      render({
        title: data.display_title,
        tracks: data.tracks,
        searchCacheId: data.search_cache_id,
        fixes: data.fixes,
        warnings: data.warnings,
        chips: [
          [INTENT_LABEL[data.intent] ?? data.intent, "chip-accent"],
          data.cached ? ["⚡ instant", "chip-teal"] : null,
          [`${data.tracks.length} tracks`],
        ].filter(Boolean),
      });
      sync.now();
    } catch (err) {
      root.setAttribute("aria-busy", "false");
      root.replaceChildren(h("p", { class: "empty muted" }, humanError(err)));
    }
  }

  async function openPlaylist(id, label) {
    skeleton(label ?? "");
    try {
      const { data } = await api.get(`/api/catalog/playlists/${id}/`);
      render({ title: data.display_title, tracks: data.tracks, searchCacheId: id, chips: [["📀 Playlist"]] });
    } catch (err) {
      toastError(err, { code });
    }
  }

  async function openTrack(id) {
    try {
      const { data } = await api.get(`/api/catalog/tracks/${id}/`);
      render({ title: data.title, tracks: [data], chips: [["🎵 Track"]] });
    } catch (err) {
      toastError(err, { code });
    }
  }

  store.subscribe(
    (s) => s.queue,
    () => {
      const queued = queuedTrackIds(store.get());
      root.querySelectorAll(".track-row").forEach((row) => setInQueue(row, queued.has(Number(row.dataset.trackId))));
    },
  );

  return { search, openPlaylist, openTrack, render };
}
