// Server clock (§7.3): offset from the minimum-RTT sample of the last N. Pure and DOM-free.
export function createClock({ maxSamples = 8, maxRtt = 1500, now = () => Date.now() } = {}) {
  const samples = [];
  return {
    addSample(serverNowMs, rttMs, clientNowMs = now()) {
      if (!Number.isFinite(serverNowMs) || rttMs > maxRtt) return false;
      samples.push({ rtt: rttMs, offset: serverNowMs - (clientNowMs - rttMs / 2) });
      if (samples.length > maxSamples) samples.shift();
      return true;
    },
    offset() {
      if (!samples.length) return 0;
      return samples.reduce((best, s) => (s.rtt < best.rtt ? s : best)).offset;
    },
    bestRtt() {
      return samples.length ? Math.min(...samples.map((s) => s.rtt)) : null;
    },
    serverNow() {
      return now() + this.offset();
    },
    get size() {
      return samples.length;
    },
  };
}
