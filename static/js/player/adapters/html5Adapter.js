// <audio> adapter: crossorigin element → MediaElementSource → per-track gain → shared bus.
// If CORS fails (media error, or a silent analyser while playing) the element is rebuilt
// without crossorigin and without Web Audio; volume then goes through element.volume (R1).
export class Html5Adapter {
  constructor({ bus = null, label = "A" } = {}) {
    this.bus = bus; // { ctx, input } from syncPlayer, or null before unlock
    this.label = label;
    this.listeners = new Map();
    this.gainValue = 1;
    this.supportsRate = true;
    this.mode = "webaudio";
    this.src = null;
    this._build(true);
  }

  _build(withCors) {
    if (this.el) {
      this.el.pause();
      this.el.removeAttribute("src");
      this.el.load();
    }
    const el = new Audio();
    el.preload = "auto";
    el.preservesPitch = true;
    if (withCors) el.crossOrigin = "anonymous";
    for (const name of ["playing", "ended", "error", "seeked", "waiting", "pause"]) {
      el.addEventListener(name, (event) => this._emit(name, event));
    }
    el.addEventListener("error", () => {
      if (withCors && this.src && this.mode === "webaudio") this.fallback();
    });
    this.el = el;
    this.node = null;
    this.gain = null;
    this.mode = withCors ? "webaudio" : "element";
    this._wire();
  }

  _wire() {
    if (!this.bus || this.mode !== "webaudio" || this.node) return;
    try {
      this.node = this.bus.ctx.createMediaElementSource(this.el);
      this.gain = this.bus.ctx.createGain();
      this.gain.gain.value = this.gainValue;
      this.node.connect(this.gain).connect(this.bus.input);
      this.el.volume = 1;
    } catch {
      this.mode = "element";
    }
  }

  attach(bus) {
    this.bus = bus;
    this._wire();
    this._applyElementVolume();
  }

  fallback() {
    const { src, el } = this;
    const at = el?.currentTime ?? 0;
    const wasPlaying = el && !el.paused;
    this._build(false);
    this._emit("fallback", {});
    if (src) {
      this.load(src, at);
      if (wasPlaying) this.play().catch(() => {});
    }
  }

  load(src, startSec = 0) {
    this.src = src;
    this.el.src = src;
    const seek = () => {
      try {
        this.el.currentTime = startSec;
      } catch {
        /* not seekable yet */
      }
    };
    if (this.el.readyState >= 1) seek();
    else this.el.addEventListener("loadedmetadata", seek, { once: true });
  }

  play() {
    return this.el.play();
  }

  pause() {
    this.el.pause();
  }

  stop() {
    this.el.pause();
    this.src = null;
    this.el.removeAttribute("src");
    this.el.load();
  }

  seekTo(sec) {
    try {
      this.el.currentTime = Math.max(0, sec);
    } catch {
      /* ignore */
    }
  }

  getCurrentTime() {
    return this.el.currentTime || 0;
  }

  setRate(rate) {
    if (this.el.playbackRate !== rate) this.el.playbackRate = rate;
  }

  get paused() {
    return this.el.paused;
  }

  // Track-level gain (0..1) used for crossfades; master volume/ducking live on the bus.
  setGain(value, rampMs = 0) {
    this.gainValue = value;
    if (this.gain && this.bus) {
      const t = this.bus.ctx.currentTime;
      this.gain.gain.cancelScheduledValues(t);
      this.gain.gain.setValueAtTime(this.gain.gain.value, t);
      this.gain.gain.linearRampToValueAtTime(value, t + rampMs / 1000);
    } else {
      this._applyElementVolume();
    }
  }

  setElementMaster(master) {
    this.elementMaster = master;
    this._applyElementVolume();
  }

  _applyElementVolume() {
    if (this.mode !== "webaudio" || !this.gain) {
      this.el.volume = Math.min(1, Math.max(0, this.gainValue * (this.elementMaster ?? 1)));
    }
  }

  on(name, cb) {
    if (!this.listeners.has(name)) this.listeners.set(name, new Set());
    this.listeners.get(name).add(cb);
    return () => this.listeners.get(name).delete(cb);
  }

  _emit(name, event) {
    this.listeners.get(name)?.forEach((cb) => cb(event, this));
  }

  destroy() {
    this.stop();
    this.listeners.clear();
    try {
      this.node?.disconnect();
      this.gain?.disconnect();
    } catch {
      /* ignore */
    }
  }
}
