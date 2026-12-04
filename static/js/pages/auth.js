import { api, ensureCsrf } from "../core/api.js";
import { $, pageData, setFieldErrors, toastError } from "../core/dom.js";

const form = $("#auth-form");
const mode = form.dataset.mode;
const { next } = pageData();
const submit = $('button[type="submit"]', form);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = Object.fromEntries(new FormData(form));
  if (mode === "register" && !body.display_name) delete body.display_name;
  submit.disabled = true;
  try {
    await ensureCsrf();
    await api.post(`/api/auth/${mode}/`, body, { redirectOn401: false });
    location.href = next || "/lobby";
  } catch (err) {
    if (err.code === "VALIDATION_ERROR") setFieldErrors(form, err.details);
    else toastError(err);
  } finally {
    submit.disabled = false;
  }
});
