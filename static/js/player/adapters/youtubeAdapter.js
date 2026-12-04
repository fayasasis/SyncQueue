// YouTube IFrame adapter (ADR-12): same interface as Html5Adapter; seek-only drift control.
let apiPromise = null;

function loadApi() {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  apiPromise ??= new Promise((resolve, reject) => {
    const previous = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      previous?.();
      resolve(window.YT);
    };
    const script = document.createElement("script");
    script.src = "https://www.youtube.com/iframe_api";
    script.onerror = () => reject(new Error("YouTube API failed to load"));
    document.head.append(script);
  });
  return apiPromise;
}

export async function createYoutubeAdapter(host) {
  const YT = await loadApi();
  const mount = document.createElement("div");
  host.replaceChildren(mount);
  host.hidden = false;
  const listeners = new Map();
  let ready;
  const readyPromise = new Promise((resolve) => (ready = resolve));
  let pendingVolume = 80;
  const emit = (name) => listeners.get(name)?.forEach((cb) => cb());

  const player = new YT.Player(mount, {
    width: "100%",
    height: "100%",
    playerVars: { controls: 0, disablekb: 1, playsinline: 1, rel: 0, modestbranding: 1 },
    events: {
      onReady: () => {
        player.setVolume(pendingVolume);
        ready();
      },
      onStateChange: ({ data }) => {
        if (data === YT.PlayerState.PLAYING) emit("playing");
        if (data === YT.PlayerState.ENDED) emit("ended");
        if (data === YT.PlayerState.BUFFERING) emit("waiting");
      },
      onError: () => emit("error"),
    },
  });
  await readyPromise;

  return {
    supportsRate: false, // quantized rates → seek-only drift control (§7.3)
    src: null,
    load(videoId, startSec = 0) {
      this.src = videoId;
      host.hidden = false;
      player.loadVideoById({ videoId, startSeconds: startSec });
    },
    play() {
      player.playVideo();
      return Promise.resolve();
    },
    pause() {
      player.pauseVideo();
    },
    stop() {
      this.src = null;
      player.stopVideo?.();
      host.hidden = true;
    },
    seekTo(sec) {
      player.seekTo(Math.max(0, sec), true);
      emit("seeked");
    },
    getCurrentTime() {
      return player.getCurrentTime?.() ?? 0;
    },
    setRate() {},
    setVolume(v) {
      pendingVolume = Math.round(Math.min(1, Math.max(0, v)) * 100);
      player.setVolume?.(pendingVolume);
    },
    get paused() {
      return player.getPlayerState?.() !== YT.PlayerState.PLAYING;
    },
    on(name, cb) {
      if (!listeners.has(name)) listeners.set(name, new Set());
      listeners.get(name).add(cb);
    },
    analyser: null,
  };
}
