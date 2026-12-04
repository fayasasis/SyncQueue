// Room shared crates (FR-2.3): every in-room search is browsable by everyone.
import { api } from "../core/api.js";
import { $, fmtAgo, h, toast, toastError } from "../core/dom.js";
import { queuedTrackIds, trackRow } from "../search/trackRow.js";

export function mountCrates({ store, code, sync, preview, addTrack, confirm }) {
  const list = $("#crate-list");
  const count = $("#crate-count");
  const expanded = new Map(); // crate id → tracks

  async function toggle(crate) {
    if (expanded.has(crate.id)) {
      expanded.delete(crate.id);
      return render();
    }
    try {
      const { data } = await api.get(`/api/rooms/${code}/crates/${crate.id}/`);
      expanded.set(crate.id, data.tracks);
      render();
    } catch (err) {
      toastError(err, { code });
    }
  }

  async function queueAll(crate) {
    try {
      const { data } = await api.post(`/api/rooms/${code}/queue/`, { crate_id: crate.id });
      toast(`Added ${data.accepted.length} of ${crate.track_count} from “${crate.title}”.`, { kind: "success" });
      sync.now();
    } catch (err) {
      toastError(err, { code });
    }
  }

  async function remove(crate) {
    if (!(await confirm("Delete this crate?", `“${crate.title}” disappears for everyone.`))) return;
    try {
      await api.del(`/api/rooms/${code}/crates/${crate.id}/`);
      expanded.delete(crate.id);
      sync.now();
    } catch (err) {
      toastError(err, { code });
    }
  }

  function render() {
    const s = store.get();
    const crates = s.crates ?? [];
    count.textContent = crates.length ? String(crates.length) : "";
    if (!crates.length) {
      list.replaceChildren(h("li", { class: "empty muted" }, "Searches made in this room show up here for everyone."));
      return;
    }
    const queued = queuedTrackIds(s);
    list.replaceChildren(
      ...crates.map((crate) => {
        const open = expanded.has(crate.id);
        return h(
          "li",
          { class: "crate" },
          h(
            "button",
            { class: "crate-head", type: "button", "aria-expanded": String(open), onclick: () => toggle(crate) },
            h("span", {}, h("span", { class: "crate-title" }, crate.title), h("br"),
              h("small", { class: "muted" }, `${crate.shared_by ?? "Someone"} · ${crate.track_count} tracks · ${fmtAgo(crate.last_shared_at_ms)}`)),
            h("span", { "aria-hidden": "true" }, open ? "▾" : "▸"),
          ),
          open &&
            h(
              "div",
              {},
              h(
                "div",
                { class: "row" },
                h("button", { class: "btn btn-ghost", type: "button", onclick: () => queueAll(crate) }, "Queue All"),
                s.me?.can?.moderate &&
                  h("button", { class: "btn btn-danger", type: "button", onclick: () => remove(crate) }, "Delete crate"),
              ),
              h(
                "ul",
                { class: "track-list" },
                expanded.get(crate.id).map((t) => trackRow(t, { preview, onAdd: addTrack, inQueue: queued.has(t.id) })),
              ),
            ),
        );
      }),
    );
  }

  store.subscribe((s) => s.crates, render, { immediate: true });
  store.subscribe((s) => s.queue, render);
}
