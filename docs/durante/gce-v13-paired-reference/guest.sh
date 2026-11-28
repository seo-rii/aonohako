#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
exec bash bootstrap.sh "$1" "$PWD/plan.json"
