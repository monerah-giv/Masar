#!/usr/bin/env bash
# Adds any missing record types/fields to one CloudKit environment, then checks the result.
# Used by .github/workflows/cloudkit.yml; needs APPLE_TEAM_ID, TOKEN (management token) and CONTAINER.
set -euo pipefail
env="$1"
TEAM=$(printf '%s' "$APPLE_TEAM_ID" | tr -d '[:space:]')
CLOUDKIT_MANAGEMENT_TOKEN=$(printf '%s' "$TOKEN" | tr -d '[:space:]')
echo "::add-mask::$CLOUDKIT_MANAGEMENT_TOKEN"
export CLOUDKIT_MANAGEMENT_TOKEN
d="$RUNNER_TEMP/$env"; mkdir -p "$d"
ck() { xcrun cktool "$@" --team-id "$TEAM" --container-id "$CONTAINER" --environment "$env"; }

if ! ck export-schema --output-file "$d/current.ckdb"; then
  echo "::error::Could not read the $env schema of $CONTAINER. Check that CLOUDKIT_MANAGEMENT_TOKEN is a management token (not a user token) and APPLE_TEAM_ID is the team that owns the container."
  exit 1
fi
echo "Current $env record types: $(grep -oE 'RECORD TYPE [A-Za-z_0-9]+' "$d/current.ckdb" | cut -d' ' -f3 | xargs)"

if python3 tools/ck_schema.py check "$d/current.ckdb"; then
  echo "::notice::$env already has every record type the app needs; nothing to change."
  exit 0
fi

python3 tools/ck_schema.py merge "$d/current.ckdb" "$d/wanted.ckdb"
if ! ck import-schema --validate --file "$d/wanted.ckdb"; then
  if [ "$env" = production ]; then
    echo "::error::Production refused the import. Development is ready: open https://icloud.developer.apple.com → $CONTAINER → Deploy Schema Changes → Deploy."
  else
    echo "::error::The $env import failed; the schema sent is printed above."
    cat "$d/wanted.ckdb"
  fi
  exit 1
fi

ck export-schema --output-file "$d/after.ckdb"
result=$(python3 tools/ck_schema.py check "$d/after.ckdb")
echo "::notice::$env: $result"
