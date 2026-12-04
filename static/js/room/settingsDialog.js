// Host-only room settings dialog (FR-7.1).
import { api } from "../core/api.js";
import { $, setFieldErrors, toast, toastError } from "../core/dom.js";

export function mountSettings({ store, code, sync }) {
  const btn = $("#settings-btn");
  const dialog = $("#settings-dialog");
  const form = $("#settings-form");
  const pct = $("#s-pct");
  pct.addEventListener("input", () => ($("#s-pct-out").textContent = pct.value));

  store.subscribe((s) => s.me?.can?.playback, (isHost) => (btn.hidden = !isHost), { immediate: true });

  btn.addEventListener("click", () => {
    const { room } = store.get();
    if (!room) return;
    setFieldErrors(form);
    form.elements.name.value = room.name;
    form.elements.is_public.checked = room.settings.is_public;
    pct.value = room.settings.skip_threshold_pct;
    $("#s-pct-out").textContent = pct.value;
    form.elements.max_tracks_per_user.value = room.settings.max_tracks_per_user;
    form.elements.auto_dj_enabled.checked = room.settings.auto_dj_enabled;
    dialog.showModal();
  });

  form.addEventListener("submit", async (event) => {
    if (event.submitter?.value === "cancel") return;
    event.preventDefault();
    const body = {
      name: form.elements.name.value.trim(),
      is_public: form.elements.is_public.checked,
      skip_threshold_pct: Number(pct.value),
      max_tracks_per_user: Number(form.elements.max_tracks_per_user.value),
      auto_dj_enabled: form.elements.auto_dj_enabled.checked,
    };
    try {
      await api.patch(`/api/rooms/${code}/settings/`, body);
      dialog.close();
      toast("Room settings saved.", { kind: "success" });
      sync.now();
    } catch (err) {
      if (err.code === "VALIDATION_ERROR") setFieldErrors(form, err.details);
      else toastError(err, { code });
    }
  });
}
