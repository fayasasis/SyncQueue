#!/bin/sh
# Periodic ops loop (every 5 min): end abandoned rooms, hand off idle hosts, purge caches,
# freeze missing final recaps.
set -e
while true; do
  python manage.py sweep_rooms        || echo "sweep_rooms failed"
  python manage.py purge_search_cache || echo "purge_search_cache failed"
  python manage.py finalize_recaps    || echo "finalize_recaps failed"
  sleep "${SCHEDULER_INTERVAL_S:-300}"
done
