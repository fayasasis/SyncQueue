// Mirrors apps/queue_eng/services/ranking.py RANK_ORDER exactly:
// pinned desc, ai_pick asc, vote_score desc, created_at asc, id asc.
export function compareQueue(a, b) {
  return (
    Number(b.is_pinned) - Number(a.is_pinned) ||
    Number(a.is_ai_pick) - Number(b.is_ai_pick) ||
    b.vote_score - a.vote_score ||
    a.created_at_ms - b.created_at_ms ||
    a.id - b.id
  );
}

export function rankQueue(items) {
  return [...items].sort(compareQueue).map((item, i) => ({ ...item, rank: i + 1 }));
}
