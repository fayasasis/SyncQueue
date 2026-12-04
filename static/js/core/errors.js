// Error code → human copy + optional action (§9.4).
const COPY = {
  NETWORK: "You're offline — we'll keep retrying.",
  NOT_AUTHENTICATED: "Please log in again.",
  NOT_A_MEMBER: "You're not in this room yet.",
  FORBIDDEN_ROLE: "Your role doesn't allow that — the host may have changed it.",
  ROOM_ENDED: "This room has ended.",
  STALE_TRACK: "The track just changed — refreshing.",
  DUPLICATE_IN_QUEUE: "That track is already in the queue.",
  QUEUE_CAP_REACHED: "You've reached your queue limit — wait for one of yours to play.",
  SELF_VOTE: "You can't vote on your own track.",
  PIN_LIMIT: "Only 3 tracks can be pinned at once.",
  NOT_PLAYABLE: "That track has no playable source.",
  THROTTLED: "Slow down a little — try again in a moment.",
  VALIDATION_ERROR: "Please check the highlighted fields.",
  NOT_FOUND: "That no longer exists.",
  CSRF_FAILED: "Your session expired — reload the page.",
};

export function humanError(err) {
  if (!err) return "Something went wrong.";
  if (err.code === "QUEUE_CAP_REACHED" && err.details?.cap) {
    return `You already have ${err.details.cap} tracks queued — wait for one to play.`;
  }
  return COPY[err.code] ?? err.message ?? "Something went wrong.";
}

export function errorAction(err, { code } = {}) {
  if (err?.code === "ROOM_ENDED" && code) return { label: "See recap", href: `/r/${code}/recap` };
  if (err?.code === "NOT_AUTHENTICATED") return { label: "Log in", href: "/login" };
  return null;
}
