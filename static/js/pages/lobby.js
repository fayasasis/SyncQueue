import { api, ensureCsrf } from "../core/api.js";
import { $, $$, clone, formatCodeInput, h, normalizeCode, setFieldErrors, toast, toastError } from "../core/dom.js";

const grid = $("#rooms");
const tabs = $$('[role="tab"]');
let scope = "public";

const STATE_LABEL = { IDLE: "Idle", PLAYING: "Playing", PAUSED: "Paused", ENDED: "Ended" };

async function load() {
  grid.setAttribute("aria-busy", "true");
  grid.replaceChildren(...Array.from({ length: 3 }, () => h("div", { class: "skeleton card" })));
  try {
    const { data } = await api.get(`/api/rooms/?scope=${scope}`);
    render(data.results);
  } catch (err) {
    toastError(err);
    grid.replaceChildren();
  } finally {
    grid.setAttribute("aria-busy", "false");
  }
}

function render(rooms) {
  if (!rooms.length) {
    const copy = scope === "public" ? "No public rooms are live right now — start one!" : "You haven't joined any rooms yet.";
    grid.replaceChildren(h("p", { class: "empty-state" }, copy));
    return;
  }
  grid.replaceChildren(
    ...rooms.map((room) => {
      const card = clone("room-card-tpl");
      card.href = room.state === "ENDED" ? `/r/${room.code}/recap` : `/r/${room.code}`;
      $(".room-name", card).textContent = room.name;
      $(".code-chip", card).textContent = room.display_code;
      $(".room-meta", card).textContent = `Hosted by ${room.host.display_name}${room.my_role ? ` · you are ${room.my_role.replace("_", "-").toLowerCase()}` : ""}`;
      $(".state-chip", card).textContent = STATE_LABEL[room.state] ?? room.state;
      $(".listeners", card).textContent = `${room.active_count} listening`;
      return card;
    }),
  );
}

tabs.forEach((tab) =>
  tab.addEventListener("click", () => {
    scope = tab.dataset.scope;
    tabs.forEach((t) => t.setAttribute("aria-selected", String(t === tab)));
    grid.setAttribute("aria-labelledby", tab.id);
    load();
  }),
);

const joinInput = $("#lobby-code");
formatCodeInput(joinInput);
$("#lobby-join").addEventListener("submit", (event) => {
  event.preventDefault();
  const code = normalizeCode(joinInput.value);
  if (code.length === 6) location.href = `/r/${code}`;
  else toast("Room codes look like ABC-234.", { kind: "error" });
});

const dialog = $("#create-dialog");
const form = $("#create-form");
const pct = $("#c-pct");
pct.addEventListener("input", () => ($("#c-pct-out").textContent = pct.value));
$("#open-create").addEventListener("click", () => {
  setFieldErrors(form);
  dialog.showModal();
  $("#c-name").focus();
});
form.addEventListener("submit", async (event) => {
  if (event.submitter?.value === "cancel") return;
  event.preventDefault();
  const fd = new FormData(form);
  const body = {
    name: fd.get("name").trim(),
    is_public: fd.has("is_public"),
    skip_threshold_pct: Number(fd.get("skip_threshold_pct")),
    max_tracks_per_user: Number(fd.get("max_tracks_per_user")),
    auto_dj_enabled: fd.has("auto_dj_enabled"),
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata",
  };
  if (!body.name) return setFieldErrors(form, { name: ["Give your room a name."] });
  const submit = $("#create-submit");
  submit.disabled = true;
  try {
    await ensureCsrf();
    let data;
    try {
      ({ data } = await api.post("/api/rooms/", body));
    } catch (err) {
      if (err.code === "VALIDATION_ERROR" && err.details?.timezone) {
        ({ data } = await api.post("/api/rooms/", { ...body, timezone: "UTC" }));
      } else {
        throw err;
      }
    }
    location.href = `/r/${data.code}`;
  } catch (err) {
    if (err.code === "VALIDATION_ERROR") setFieldErrors(form, err.details);
    else toastError(err);
  } finally {
    submit.disabled = false;
  }
});

load();
