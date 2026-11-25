#!/usr/bin/env bash
set -euo pipefail

url="${1:?Usage: check-health.sh URL}"
status=$(curl --fail --silent --show-error --retry 10 --retry-all-errors --retry-delay 1 --retry-max-time 15 --max-time 3 "$url")

if [[ "$status" != Healthy ]]; then
  printf 'Unexpected health response from %s: %s\n' "$url" "$status" >&2
  exit 1
fi

printf 'Health check passed at %s\n' "$url"
