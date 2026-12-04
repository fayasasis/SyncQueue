import { api } from "../core/api.js";
import { $, h, toastError } from "../core/dom.js";

const list = $("#history");
const more = $("#more");
let page = 1;

async function load() {
  list.setAttribute("aria-busy", "true");
  try {
    const { data } = await api.get(`/api/auth/me/sessions/?page=${page}`);
    if (page === 1 && !data.results.length) {
      list.replaceChildren(h("li", { class: "empty-state" }, "No sessions yet — join or create a room from the lobby."));
    }
    list.append(
      ...data.results.map((s) =>
        h(
          "li",
          { class: "card history-item" },
          h("span", { class: "badge-emoji", "aria-hidden": "true" }, s.my_badge?.emoji ?? "🎵"),
          h(
            "div",
            {},
            h("strong", {}, s.room_name),
            h("br"),
            h(
              "small",
              { class: "muted" },
              `${s.display_code} · ${s.role.replace("_", "-").toLowerCase()} · joined ${new Date(s.joined_at_ms).toLocaleDateString()}${s.my_badge ? ` · ${s.my_badge.title}` : ""}`,
            ),
          ),
          h(
            "a",
            { class: "btn btn-ghost", href: s.state === "ENDED" ? `/r/${s.room_code}/recap` : `/r/${s.room_code}` },
            s.state === "ENDED" ? "Recap" : "Open",
          ),
        ),
      ),
    );
    more.hidden = !data.next_page;
    page = data.next_page ?? page;
  } catch (err) {
    toastError(err);
  } finally {
    list.setAttribute("aria-busy", "false");
  }
}

more.addEventListener("click", load);
load();
