#!/usr/bin/env bash
# A short scripted walkthrough: one wallet scan, one single-token audit, then JSON.
#
#   ./demo/demo.sh                 # uses the demo wallet below
#   ./demo/demo.sh <WALLET>        # any wallet you like
set -euo pipefail

cd "$(dirname "$0")/.."

WALLET="${1:-UpDAs5c2KjEFzoX9xEgjvEWfZdgaXJCLj6b9bea3VgF}"
# A token that still has its mint and freeze authorities switched on.
MINT="5oSoANcLqQjEZ31ngvMmsd71LPUndwhKTe8bMmCysBMe"

echo
echo "== 1. Full wallet scan ================================================="
echo
python3 -m solguard scan "$WALLET" --limit 12 --top 3 || true

echo
echo "== 2. One token, in detail ============================================="
echo
python3 -m solguard token "$MINT" --amount 582 || true

echo
echo "== 3. The same data as JSON ============================================"
echo
python3 -m solguard scan "$WALLET" --json --max-quotes 2 | head -30 || true
