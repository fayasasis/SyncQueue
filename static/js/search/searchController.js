// ARIA 1.2 combobox with live suggest (FR-1.1): 250 ms debounce, stale responses discarded.
import { api } from "../core/api.js";
import { $, h } from "../core/dom.js";

const ICON = { track: "🎵", playlist: "📀", keyword: "🔤" };
const DEBOUNCE_MS = 250;

export function mountSearch({ onSearch, onOpenPlaylist, onOpenTrack }) {
  const form = $("#search-form");
  const input = $("#search-input");
  const list = $("#suggest-list");
  let items = [];
  let active = -1;
  let timer = null;
  let controller = null;

  function close() {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  }

  function highlight(index) {
    active = index;
    [...list.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === index)));
    if (index >= 0) input.setAttribute("aria-activedescendant", `opt-${index}`);
    else input.removeAttribute("aria-activedescendant");
  }

  function render() {
    if (!items.length) return close();
    list.replaceChildren(
      ...items.map((item, i) =>
        h(
          "li",
          {
            id: `opt-${i}`,
            role: "option",
            "aria-selected": "false",
            onmousedown: (event) => {
              event.preventDefault();
              choose(i);
            },
          },
          h("span", { "aria-hidden": "true" }, ICON[item.type] ?? "•"),
          h("span", {}, item.label),
          h("span", { class: "opt-sub" }, item.sublabel ?? ""),
        ),
      ),
    );
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
  }

  async function fetchSuggest(q) {
    controller?.abort();
    controller = new AbortController();
    try {
      const { data } = await api.get(`/api/catalog/suggest/?q=${encodeURIComponent(q)}`, {
        signal: controller.signal,
      });
      if (input.value.trim() !== q) return; // stale
      items = data.items;
      render();
    } catch (err) {
      if (err.name !== "AbortError") close();
    }
  }

  function choose(index) {
    const item = items[index];
    close();
    if (!item) return;
    if (item.type === "playlist") onOpenPlaylist(item.search_cache_id, item.label);
    else if (item.type === "track") onOpenTrack(item.track_id);
    else {
      input.value = item.label;
      onSearch(item.label);
    }
  }

  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 2) {
      items = [];
      close();
      return;
    }
    timer = setTimeout(() => fetchSuggest(q), DEBOUNCE_MS);
  });

  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" && items.length) {
      event.preventDefault();
      if (list.hidden) render();
      highlight((active + 1) % items.length);
    } else if (event.key === "ArrowUp" && items.length) {
      event.preventDefault();
      highlight(active <= 0 ? items.length - 1 : active - 1);
    } else if (event.key === "Escape") {
      close();
    } else if (event.key === "Enter" && active >= 0 && !list.hidden) {
      event.preventDefault();
      choose(active);
    }
  });
  input.addEventListener("blur", () => setTimeout(close, 120));

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(timer);
    controller?.abort();
    close();
    const q = input.value.trim();
    if (q) onSearch(q);
  });

  return { focus: () => input.focus(), setValue: (v) => (input.value = v) };
}
