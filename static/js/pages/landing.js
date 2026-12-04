import { $, formatCodeInput, normalizeCode, toast } from "../core/dom.js";

const form = $("#join-form");
const input = $("#join-code");
formatCodeInput(input);
form.addEventListener("submit", (event) => {
  event.preventDefault();
  const code = normalizeCode(input.value);
  if (code.length !== 6) {
    toast("Room codes look like ABC-234.", { kind: "error" });
    input.focus();
    return;
  }
  location.href = `/r/${code}`;
});
