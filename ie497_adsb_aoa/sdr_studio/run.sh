#!/usr/bin/env bash
# One-command launch for SDR Research Studio.
set -euo pipefail
cd "$(dirname "$0")"
exec python3 -m sdr_studio "$@"
