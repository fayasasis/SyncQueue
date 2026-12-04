// Activity feed (ADR-07): human-readable room events, newest first.
import { $, announce, fmtAgo, h } from "../core/dom.js";

const ICON = {
  JOINED: "👋", LEFT: "🚪", SEARCHED: "🔎", QUEUED: "➕", BULK_QUEUED: "📥", REMOVED: "🗑",
  PINNED: "📌", SKIP_VOTED: "🗳", SKIPPED: "⏭", TRACK_STARTED: "▶", AUTO_DJ_PICK: "🤖",
  ROLE_CHANGED: "⭐", SETTINGS_CHANGED: "⚙", PLAYBACK: "⏯", ROOM_ENDED: "🏁",
};
const ROLE = { HOST: "the host", CO_DJ: "a Co-DJ", LISTENER: "a listener" };

export function describe(e) {
  const who = e.actor ?? "Someone";
  const p = e.payload ?? {};
  switch (e.type) {
    case "JOINED": return p.rejoin ? `${who} is back` : `${who} joined`;
    case "LEFT": return `${who} left`;
    case "SEARCHED": return `${who} searched “${p.query}” → ${p.track_count} tracks`;
    case "QUEUED": return `${who} queued “${p.title}”`;
    case "BULK_QUEUED": return `${who} queued ${p.count} tracks starting with “${p.title}”`;
    case "REMOVED": return `${who} removed “${p.title}”`;
    case "PINNED": return `${who} pinned “${p.title}”`;
    case "SKIP_VOTED": return `${who} voted to skip`;
    case "SKIPPED": return p.reason === "HOST_SKIP" ? `Host skipped “${p.title}”` : `Skip passed — “${p.title}” skipped`;
    case "TRACK_STARTED": return `Now playing “${p.title}”${p.ai ? " (Auto-DJ)" : ""}`;
    case "AUTO_DJ_PICK": return `Auto-DJ picked “${p.title}”`;
    case "ROLE_CHANGED": return `${p.display_name} is now ${ROLE[p.role] ?? p.role}${p.reason === "host_inactive" ? " (host was away)" : ""}`;
    case "SETTINGS_CHANGED": return `${who} updated room settings`;
    case "PLAYBACK": return `${who} ${({ play: "resumed", pause: "paused", seek: "seeked" })[p.action] ?? p.action} playback`;
    case "ROOM_ENDED": return `${who} ended the room`;
    default: return e.type;
  }
}

export function mountActivity({ store }) {
  const list = $("#activity");
  const seen = new Set();
  let first = true;

  store.subscribe(
    (s) => s.events,
    (events = []) => {
      const nodes = [...events].reverse().map((e) => {
        const fresh = !first && !seen.has(e.id);
        seen.add(e.id);
        if (fresh && (e.type === "SKIPPED" || e.type === "TRACK_STARTED")) announce(describe(e));
        return h(
          "li",
          { class: fresh ? "fresh" : "" },
          h("span", { "aria-hidden": "true" }, ICON[e.type] ?? "•"),
          h("span", {}, describe(e), h("time", { datetime: new Date(e.at_ms).toISOString() }, fmtAgo(e.at_ms))),
        );
      });
      list.replaceChildren(...nodes);
      first = false;
    },
    { immediate: true },
  );
}
