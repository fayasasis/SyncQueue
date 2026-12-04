// Tiny observable store: set() shallow-merges; subscribe(selector, cb) fires on identity change.
export function createStore(initial) {
  let state = initial;
  const subs = new Set();
  return {
    get: () => state,
    set(patch) {
      const prev = state;
      state = { ...state, ...patch };
      subs.forEach((s) => s(state, prev));
    },
    subscribe(selector, cb, { immediate = false } = {}) {
      let last = selector(state);
      const s = (st) => {
        const v = selector(st);
        if (v !== last) {
          last = v;
          cb(v, st);
        }
      };
      subs.add(s);
      if (immediate) cb(last, state);
      return () => subs.delete(s);
    },
  };
}

export function mergeEvents(existing = [], incoming = [], cap = 100) {
  if (!incoming.length) return existing;
  const seen = new Set(existing.map((e) => e.id));
  const merged = existing.concat(incoming.filter((e) => !seen.has(e.id)));
  return merged.slice(-cap);
}
