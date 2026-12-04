import { api } from "../core/api.js";
import { $, fmtTime, h, pageData, toast, toastError } from "../core/dom.js";
import { energyChart } from "../recap/energyChart.js";
import { EMOJI } from "../room/reactions.js";

const { code } = pageData();
const ARC_LABEL = {
  SLOW_BURN: "Slow burn",
  COOL_DOWN: "Cool down",
  PEAK_AND_LAND: "Peak & land",
  ROLLERCOASTER: "Rollercoaster",
  STEADY_CRUISE: "Steady cruise",
};
let recap = null;

function stat(label, value) {
  return h("div", { class: "card stat" }, h("span", { class: "muted" }, label), h("span", { class: "value" }, value));
}

function render(data) {
  recap = data;
  const s = data.stats;
  $("#recap").setAttribute("aria-busy", "false");
  $("#live-banner").hidden = data.is_final;
  $("#recap-room").textContent = data.room.name;
  $("#recap-summary").textContent = data.summary;
  $("#arc-shape").textContent = ARC_LABEL[s.arc_shape] ?? s.arc_shape;
  $("#stat-grid").replaceChildren(
    stat("Tracks played", s.tracks_played),
    stat("Skip survival", `${Math.round(s.skip_survival_rate * 100)}%`),
    stat("Auto-DJ picks", s.ai_picks),
    stat("Listening time", fmtTime(s.total_listening_ms)),
    stat("Peak listeners", s.peak_listeners),
    stat("Contributors", s.unique_contributors),
    stat("Live reactions", s.total_reactions ?? 0),
  );
  const fav = s.crowd_favourite;
  $("#crowd-fav").hidden = !fav;
  if (fav) {
    $("#fav-title").textContent = fav.title;
    $("#fav-artist").textContent = `${fav.artist}${fav.is_ai_pick ? " · 🤖 an Auto-DJ pick" : ""}`;
    $("#fav-reactions").replaceChildren(
      ...Object.entries(fav.reactions)
        .filter(([emoji]) => EMOJI[emoji])
        .sort((a, b) => b[1] - a[1])
        .map(([emoji, n]) => h("span", { class: "chip" }, `${EMOJI[emoji]} ${n}`)),
    );
  }
  $("#energy-chart").replaceChildren(energyChart(s.energy_arc ?? []));
  const mine = data.my_badge?.user_id;
  $("#badges").replaceChildren(
    ...data.badges.map((b) =>
      h(
        "li",
        { class: `card badge${b.user_id === mine ? " mine" : ""}` },
        h("span", { class: "emoji", "aria-hidden": "true" }, b.emoji),
        h("strong", {}, b.title),
        h("span", {}, b.display_name + (b.user_id === mine ? " (you)" : "")),
        h("small", { class: "muted" }, b.reason),
      ),
    ),
  );
  const chips = [
    ...s.top_moods.map((m) => ["Mood", m]),
    ...s.top_genres.map((g) => ["Genre", g]),
    ...s.top_languages.map((l) => ["Language", l]),
  ];
  $("#taste").replaceChildren(
    ...(chips.length ? chips.map(([k, v]) => h("span", { class: "chip" }, `${k}: ${v}`)) : [h("span", { class: "muted" }, "Not enough plays yet.")]),
  );
  if (data.is_final) $("#back-room").hidden = true;
}

async function load() {
  try {
    const { data } = await api.get(`/api/rooms/${code}/recap/`);
    render(data);
    if (!data.is_final) setTimeout(load, 30_000);
  } catch (err) {
    $("#recap-summary").textContent = err.code === "NOT_A_MEMBER" ? "Only people who were in this room can see its recap." : "Couldn't load the recap.";
    $("#recap").setAttribute("aria-busy", "false");
    if (err.code !== "NOT_A_MEMBER") toastError(err);
  }
}

function wrap(ctx, text, x, y, maxWidth, lineHeight, maxLines) {
  const words = text.split(" ");
  let line = "";
  let lines = 0;
  for (const word of words) {
    const test = line ? `${line} ${word}` : word;
    if (ctx.measureText(test).width > maxWidth && line) {
      ctx.fillText(line, x, y + lines * lineHeight);
      line = word;
      if (++lines >= maxLines - 1) break;
    } else {
      line = test;
    }
  }
  ctx.fillText(line, x, y + lines * lineHeight);
  return y + (lines + 1) * lineHeight;
}

async function shareImage() {
  if (!recap) return;
  const canvas = document.createElement("canvas");
  canvas.width = 1080;
  canvas.height = 1350;
  const c = canvas.getContext("2d");
  const bg = c.createLinearGradient(0, 0, 1080, 1350);
  bg.addColorStop(0, "#1b1440");
  bg.addColorStop(1, "#0e0f13");
  c.fillStyle = bg;
  c.fillRect(0, 0, 1080, 1350);
  c.fillStyle = "#9b85ff";
  c.font = "600 40px system-ui, sans-serif";
  c.fillText("SyncQueue · Session Vibe Recap", 80, 120);
  c.fillStyle = "#ecedee";
  c.font = "800 72px system-ui, sans-serif";
  c.fillText(recap.room.name.slice(0, 22), 80, 220);
  c.font = "400 36px system-ui, sans-serif";
  let y = wrap(c, recap.summary, 80, 300, 920, 50, 7);
  const s = recap.stats;
  c.font = "700 44px system-ui, sans-serif";
  y += 40;
  for (const [k, v] of [["Tracks", s.tracks_played], ["Skip survival", `${Math.round(s.skip_survival_rate * 100)}%`], ["Arc", ARC_LABEL[s.arc_shape]]]) {
    c.fillStyle = "#9ba1b0";
    c.font = "400 30px system-ui, sans-serif";
    c.fillText(k, 80, y);
    c.fillStyle = "#ecedee";
    c.font = "700 44px system-ui, sans-serif";
    c.fillText(String(v), 380, y);
    y += 70;
  }
  c.font = "600 38px system-ui, sans-serif";
  for (const b of recap.badges.slice(0, 5)) {
    c.fillText(`${b.emoji} ${b.title} — ${b.display_name}`.slice(0, 42), 80, (y += 64));
  }
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
  const file = new File([blob], `syncqueue-recap-${code}.png`, { type: "image/png" });
  if (navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file], title: "Our SyncQueue recap" });
      return;
    } catch {
      /* fall back to download */
    }
  }
  const a = h("a", { href: URL.createObjectURL(blob), download: file.name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  toast("Recap image downloaded.", { kind: "success" });
}

$("#share-img").addEventListener("click", shareImage);
load();
