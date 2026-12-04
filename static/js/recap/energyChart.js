// Hand-rolled energy-arc SVG: energy line, dashed BPM line, start/peak/end markers.
const NS = "http://www.w3.org/2000/svg";

function el(tag, attrs = {}, text) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  if (text !== undefined) node.textContent = text;
  return node;
}

export function energyChart(arc, { width = 760, height = 260 } = {}) {
  const pad = { l: 40, r: 44, t: 16, b: 30 };
  const svg = el("svg", { viewBox: `0 0 ${width} ${height}`, role: "img" });
  if (!arc.length) {
    svg.append(el("text", { x: width / 2, y: height / 2, "text-anchor": "middle" }, "No tracks played yet"));
    return svg;
  }
  const maxT = Math.max(1, ...arc.map((a) => a.t_min));
  const bpms = arc.map((a) => a.bpm ?? 0).filter(Boolean);
  const [bLo, bHi] = bpms.length ? [Math.min(...bpms) - 5, Math.max(...bpms) + 5] : [60, 180];
  const x = (t) => pad.l + (t / maxT) * (width - pad.l - pad.r);
  const yE = (e) => pad.t + (1 - e) * (height - pad.t - pad.b);
  const yB = (b) => pad.t + (1 - (b - bLo) / Math.max(1, bHi - bLo)) * (height - pad.t - pad.b);

  const defs = el("defs");
  // userSpaceOnUse: an objectBoundingBox gradient on a flat line (zero-height bbox) renders nothing.
  const grad = el("linearGradient", {
    id: "arc-gradient",
    gradientUnits: "userSpaceOnUse",
    x1: pad.l,
    x2: width - pad.r,
    y1: 0,
    y2: 0,
  });
  grad.append(el("stop", { offset: "0%", "stop-color": "#7c5cff" }), el("stop", { offset: "100%", "stop-color": "#00c2a8" }));
  defs.append(grad);
  svg.append(defs);

  svg.append(el("line", { class: "axis", x1: pad.l, x2: width - pad.r, y1: height - pad.b, y2: height - pad.b }));
  for (const e of [0, 0.5, 1]) svg.append(el("text", { x: 4, y: yE(e) + 4 }, e.toFixed(1)));
  svg.append(el("text", { x: width - pad.r + 4, y: yB(bHi) + 4 }, `${Math.round(bHi)}`));
  svg.append(el("text", { x: width - pad.r + 4, y: yB(bLo) + 4 }, `${Math.round(bLo)}`));
  svg.append(el("text", { x: pad.l, y: height - 8 }, "0 min"));
  svg.append(el("text", { x: width - pad.r, y: height - 8, "text-anchor": "end" }, `${maxT.toFixed(0)} min`));

  if (bpms.length) {
    svg.append(el("polyline", { class: "bpm-line", points: arc.filter((a) => a.bpm).map((a) => `${x(a.t_min)},${yB(a.bpm)}`).join(" ") }));
  }
  svg.append(el("polyline", { class: "line", points: arc.map((a) => `${x(a.t_min)},${yE(a.energy)}`).join(" ") }));

  const peak = arc.reduce((best, a) => (a.energy > best.energy ? a : best), arc[0]);
  for (const [point, label] of [[arc[0], "start"], [peak, "peak"], [arc.at(-1), "end"]]) {
    const dot = el("circle", { class: "marker", cx: x(point.t_min), cy: yE(point.energy), r: 5, tabindex: 0 });
    dot.append(el("title", {}, `${label}: ${point.title} · energy ${point.energy}${point.bpm ? ` · ${point.bpm} BPM` : ""}`));
    svg.append(dot);
  }
  svg.setAttribute("aria-label", `Energy started at ${arc[0].energy}, peaked at ${peak.energy} during ${peak.title}, ended at ${arc.at(-1).energy}`);
  return svg;
}
