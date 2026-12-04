// 48-bar visualizer. "real" reads the analyser; "synthetic" pulses at the track BPM (R1).
const BARS = 48;

export function createVisualizer(canvas, { getAnalyser, getBpm, isPlaying }) {
  const ctx = canvas.getContext("2d");
  const data = new Uint8Array(64);
  const seeds = Array.from({ length: BARS }, (_, i) => Math.sin(i * 12.9898) * 43758.5453 % 1);
  let raf = null;
  let mode = "real";
  let silentSince = null;
  let level = 0;

  function resize() {
    const dpr = window.devicePixelRatio || 1;
    const { width, height } = canvas.getBoundingClientRect();
    canvas.width = Math.max(1, Math.round(width * dpr));
    canvas.height = Math.max(1, Math.round(height * dpr));
  }

  function values(t) {
    const analyser = mode === "real" ? getAnalyser() : null;
    if (analyser) {
      analyser.getByteFrequencyData(data);
      const sum = data.reduce((a, b) => a + b, 0);
      if (isPlaying() && sum === 0) {
        silentSince ??= t;
        if (t - silentSince > 2000) mode = "synthetic"; // tainted/CORS-less source
      } else {
        silentSince = null;
      }
      return Array.from({ length: BARS }, (_, i) => data[Math.floor((i / BARS) * 48)] / 255);
    }
    const bpm = getBpm() || 96;
    const beat = (t / 1000) * (bpm / 60) * Math.PI * 2;
    const pulse = (Math.sin(beat) + 1) / 2;
    return seeds.map((s, i) => {
      const wobble = (Math.sin(t / 380 + i * 0.7 + Math.abs(s) * 6) + 1) / 2;
      return 0.15 + 0.6 * pulse * (0.4 + 0.6 * wobble) * (1 - i / (BARS * 1.4));
    });
  }

  function frame(t) {
    raf = null;
    if (document.hidden) return;
    const target = isPlaying() ? 1 : 0;
    level += (target - level) * 0.08;
    const { width, height } = canvas;
    ctx.clearRect(0, 0, width, height);
    const bars = values(t);
    const gap = width / BARS;
    const grad = ctx.createLinearGradient(0, height, 0, 0);
    grad.addColorStop(0, "rgba(124, 92, 255, 0.85)");
    grad.addColorStop(1, "rgba(0, 194, 168, 0.85)");
    ctx.fillStyle = grad;
    bars.forEach((v, i) => {
      const barH = Math.max(2, v * height * level);
      ctx.fillRect(i * gap + gap * 0.15, height - barH, gap * 0.7, barH);
    });
    raf = requestAnimationFrame(frame);
  }

  function start() {
    if (!raf && !document.hidden) raf = requestAnimationFrame(frame);
  }

  resize();
  new ResizeObserver(resize).observe(canvas);
  document.addEventListener("visibilitychange", start);
  start();
  return {
    setMode(next) {
      mode = next;
    },
    get mode() {
      return mode;
    },
    start,
  };
}
