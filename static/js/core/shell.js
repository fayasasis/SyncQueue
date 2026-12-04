// Runs on every page: logout button and avatar colors.
import { api, ensureCsrf } from "./api.js";
import { $$, paintColor, toastError } from "./dom.js";

$$(".avatar-dot[data-color]").forEach((el) => paintColor(el, el.dataset.color));

$$('[data-action="logout"]').forEach((btn) =>
  btn.addEventListener("click", async () => {
    try {
      await ensureCsrf();
      await api.post("/api/auth/logout/");
      location.href = "/";
    } catch (err) {
      toastError(err);
    }
  }),
);
