#!/bin/sh
# Queue a listings import by hand. Each source goes to its own queue and worker.
#
#   scripts/import.sh               import both sources from the live sites
#   scripts/import.sh otodom        import one source
#   scripts/import.sh all --offline use the synthetic fixtures instead of the live sites
#
# Prints one run ID per source. Follow progress in Grafana under "Listing imports".
set -eu
cd "$(dirname "$0")/.."

if [ "$#" -eq 0 ]; then
    set -- all
fi
exec docker compose exec -T worker-otodom python -m pipeline "$@"
