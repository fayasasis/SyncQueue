// Ranked queue (FR-4.1): keyed rows, optimistic votes with rollback, FLIP reordering.
import { api } from "../core/api.js";
import { $, announce, clone, h, paintCover, paintColor, toastError } from "../core/dom.js";
import { rankQueue } from "../core/ranking.js";

const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export function mountQueue({ store, code, sync, confirm }) {
  const list = $("#queue");
  const empty = $("#queue-empty");
  const meta = $("#queue-meta");
  const rows = new Map(); // queue item id → <li>
  const pending = new Map(); // item id → { vote_score, my_vote } optimistic overlay

  function view() {
    const s = store.get();
    const items = (s.queue ?? []).map((q) => (pending.has(q.id) ? { ...q, ...pending.get(q.id) } : q));
    return rankQueue(items);
  }

  function rowFor(item) {
    let row = rows.get(item.id);
    if (!row) {
      row = clone("queue-row-tpl");
      row.dataset.id = item.id;
      $(".vote-up", row).addEventListener("click", () => vote(item.id, 1));
      $(".vote-down", row).addEventListener("click", () => vote(item.id, -1));
      $(".q-pin", row).addEventListener("click", () => pin(item.id));
      $(".q-remove", row).addEventListener("click", () => remove(item.id));
      rows.set(item.id, row);
    }
    return row;
  }

  function fill(row, item, me) {
    const t = item.track;
    $(".q-rank", row).textContent = item.rank;
    $(".q-title", row).textContent = t.title;
    const by = item.is_ai_pick ? "Auto-DJ" : item.added_by?.display_name ?? "";
    $(".q-sub", row).textContent = [t.artist, by && `· ${by}`].filter(Boolean).join(" ");
    paintCover($(".q-cover", row), t);
    const chips = $(".q-chips", row);
    chips.replaceChildren(
      ...[
        item.is_pinned && h("span", { class: "chip chip-accent" }, "📌 Pinned"),
        item.is_ai_pick && h("span", { class: "chip chip-teal" }, "🤖 AI pick"),
        !t.has_full_stream && h("span", { class: "chip chip-warn" }, "Preview"),
      ].filter(Boolean),
    );
    row.classList.toggle("is-pinned", item.is_pinned);
    row.classList.toggle("is-ai", item.is_ai_pick);
    const up = $(".vote-up", row);
    const down = $(".vote-down", row);
    const own = item.is_mine;
    up.disabled = down.disabled = own;
    up.title = down.title = own ? "You can't vote on your own track" : "";
    up.setAttribute("aria-pressed", String(item.my_vote === 1));
    down.setAttribute("aria-pressed", String(item.my_vote === -1));
    up.setAttribute("aria-label", `Upvote ${t.title}`);
    down.setAttribute("aria-label", `Downvote ${t.title}`);
    $(".vote-score", row).textContent = item.vote_score > 0 ? `+${item.vote_score}` : String(item.vote_score);
    const moderate = me?.can?.moderate;
    const pinBtn = $(".q-pin", row);
    pinBtn.hidden = !moderate;
    pinBtn.setAttribute("aria-label", item.is_pinned ? `Unpin ${t.title}` : `Pin ${t.title}`);
    const removeBtn = $(".q-remove", row);
    removeBtn.hidden = !(moderate || own);
    removeBtn.setAttribute("aria-label", `Remove ${t.title}`);
  }

  function render() {
    const s = store.get();
    const items = view();
    const before = new Map([...rows].map(([id, el]) => [id, el.getBoundingClientRect()]));
    const keep = new Set(items.map((i) => i.id));
    for (const [id, el] of rows) {
      if (!keep.has(id)) {
        el.remove();
        rows.delete(id);
      }
    }
    items.forEach((item) => fill(rowFor(item), item, s.me));
    list.replaceChildren(...items.map((item) => rows.get(item.id)));
    if (!reducedMotion()) {
      for (const item of items) {
        const el = rows.get(item.id);
        const prev = before.get(item.id);
        if (!prev) continue;
        const dy = prev.top - el.getBoundingClientRect().top;
        if (Math.abs(dy) < 1) continue;
        el.animate([{ transform: `translateY(${dy}px)` }, { transform: "translateY(0)" }], {
          duration: 260,
          easing: "cubic-bezier(0.2, 0.7, 0.2, 1)",
        });
      }
    }
    empty.hidden = items.length > 0;
    empty.textContent = s.room?.settings?.auto_dj_enabled
      ? "Queue is empty — Auto-DJ will keep the music going."
      : "Queue is empty — add a track to start.";
    const mine = s.me?.my_active_count ?? 0;
    const quota = s.me?.can?.moderate ? `you ${mine}` : `you ${mine}/${s.me?.cap ?? "-"}`;
    meta.textContent = items.length ? `${items.length} · ${quota}` : "";
  }

  async function vote(id, value) {
    const item = view().find((q) => q.id === id);
    if (!item || item.is_mine) return;
    const next = item.my_vote === value ? 0 : value; // clicking the same arrow clears
    const optimistic = { my_vote: next, vote_score: item.vote_score + next - item.my_vote };
    const prevRank = item.rank;
    pending.set(id, optimistic);
    render();
    const newRank = view().find((q) => q.id === id)?.rank;
    if (newRank && newRank !== prevRank) announce(`${item.track.title} moved to position ${newRank}`);
    try {
      const { data } = await api.post(`/api/queue-items/${id}/vote/`, { value: next });
      pending.set(id, { my_vote: data.my_vote, vote_score: data.vote_score });
      render();
      sync.now();
    } catch (err) {
      pending.delete(id); // rollback
      render();
      if (err.code === "STALE_TRACK") sync.now();
      else toastError(err, { code });
    }
  }

  async function pin(id) {
    const item = view().find((q) => q.id === id);
    if (!item) return;
    try {
      if (item.is_pinned) await api.del(`/api/queue-items/${id}/pin/`);
      else await api.post(`/api/queue-items/${id}/pin/`);
      sync.now();
    } catch (err) {
      toastError(err, { code });
    }
  }

  async function remove(id) {
    const item = view().find((q) => q.id === id);
    if (!item) return;
    if (!item.is_mine && !(await confirm("Remove this track?", `“${item.track.title}” will leave the queue.`))) return;
    try {
      await api.del(`/api/queue-items/${id}/`);
      sync.now();
    } catch (err) {
      toastError(err, { code });
    }
  }

  // Server snapshots are authoritative: drop optimistic overlays once a fresh queue arrives.
  store.subscribe(
    (s) => s.queue,
    () => {
      pending.clear();
      render();
    },
    { immediate: true },
  );
  store.subscribe((s) => s.me, render);
  return { render, paintColor };
}
