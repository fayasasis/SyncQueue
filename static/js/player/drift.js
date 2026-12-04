// Drift engine decision (§7.3) — pure, unit-tested with node --test.
export const SEEK_THRESHOLD = 2.0;
export const RATE_THRESHOLD = 0.4;
export const SETTLE_THRESHOLD = 0.1;
export const YT_SEEK_THRESHOLD = 1.0;
export const YT_SEEK_COOLDOWN_MS = 5000;

export function decide({ expected, actual, supportsRate, lastSeekAt = -Infinity, now, seekComp = 0.15 }) {
  const drift = actual - expected;
  const magnitude = Math.abs(drift);
  if (!supportsRate) {
    return magnitude > YT_SEEK_THRESHOLD && now - lastSeekAt > YT_SEEK_COOLDOWN_MS
      ? { action: "seek", to: expected + seekComp, drift }
      : { action: "none", drift };
  }
  if (magnitude > SEEK_THRESHOLD) return { action: "seek", to: expected + seekComp, drift };
  if (magnitude > RATE_THRESHOLD) return { action: "rate", rate: drift > 0 ? 0.97 : 1.03, drift };
  if (magnitude < SETTLE_THRESHOLD) return { action: "rate", rate: 1.0, drift };
  return { action: "none", drift };
}

export function ewma(previous, sample, alpha = 0.3) {
  return previous === null || previous === undefined ? sample : alpha * sample + (1 - alpha) * previous;
}

export function expectedSeconds(playback, serverNowMs) {
  if (!playback) return 0;
  if (playback.state === "PLAYING" && playback.started_at_ms) {
    return Math.max(0, (serverNowMs - playback.started_at_ms) / 1000);
  }
  return Math.max(0, (playback.paused_offset_ms ?? 0) / 1000);
}
