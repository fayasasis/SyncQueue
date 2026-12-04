// DOM helpers. Server data is only ever written with textContent / attributes (never innerHTML).
import { errorAction, humanError } from "./errors.js";

export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "text") el.textContent = value;
    else if (key === "dataset") Object.assign(el.dataset, value);
    else if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

export function clone(templateId) {
  return document.getElementById(templateId).content.firstElementChild.cloneNode(true);
}

export function pageData() {
  const node = document.getElementById("page-data");
  return node ? JSON.parse(node.textContent) : {};
}

export function toast(message, { kind = "info", action = null, timeout = 4500 } = {}) {
  const region = document.getElementById("toasts");
  if (!region) return;
  const el = h("div", { class: `toast ${kind}` }, message);
  if (action) el.append(h("a", { href: action.href }, action.label));
  region.append(el);
  setTimeout(() => el.remove(), timeout);
}

export function toastError(err, ctx) {
  toast(humanError(err), { kind: "error", action: errorAction(err, ctx) });
}

export function announce(message) {
  const el = document.getElementById("announcer");
  if (!el) return;
  el.textContent = "";
  requestAnimationFrame(() => (el.textContent = message));
}

export function paintColor(el, color) {
  if (el && /^#[0-9a-f]{6}$/i.test(color ?? "")) el.style.setProperty("--dot", color);
}

// Deterministic placeholder cover colors per track (provider artwork is disabled in V1).
export function paintCover(el, track) {
  if (!el || !track) return;
  if (track.artwork_url) {
    el.style.backgroundImage = `url("${encodeURI(track.artwork_url)}")`;
    el.classList.add("has-art");
    return;
  }
  el.style.backgroundImage = "";
  el.classList.remove("has-art");
  let hash = 0;
  for (const ch of `${track.title}|${track.artist}`) hash = (hash * 31 + ch.codePointAt(0)) | 0;
  const hue = Math.abs(hash) % 360;
  el.style.setProperty("--cover-a", `hsl(${hue} 70% 55%)`);
  el.style.setProperty("--cover-b", `hsl(${(hue + 70) % 360} 65% 45%)`);
}

export function fmtTime(ms) {
  if (!Number.isFinite(ms) || ms < 0) ms = 0;
  const total = Math.floor(ms / 1000);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

export function fmtAgo(ms, now = Date.now()) {
  const s = Math.max(0, Math.round((now - ms) / 1000));
  if (s < 45) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(ms).toLocaleDateString();
}

export function normalizeCode(raw) {
  return (raw ?? "").replace(/[^a-z0-9]/gi, "").toUpperCase().slice(0, 6);
}

export function formatCodeInput(input) {
  input.addEventListener("input", () => {
    const code = normalizeCode(input.value);
    input.value = code.length > 3 ? `${code.slice(0, 3)}-${code.slice(3)}` : code;
  });
}

export function setFieldErrors(form, details = {}) {
  $$(".field-error, .form-error", form).forEach((el) => (el.textContent = ""));
  for (const [field, messages] of Object.entries(details)) {
    const el = $(`[data-for="${CSS.escape(field)}"]`, form) ?? $('[data-for="non_field_errors"]', form);
    if (el) el.textContent = [].concat(messages).join(" ");
  }
}
