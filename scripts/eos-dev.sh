#!/usr/bin/env bash
# Run EOS from a local checkout (EOS_SRC, default ../EOS) with data in .eos/.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
eos_src="${EOS_SRC:-$root/../EOS}"
export EOS_DIR="${EOS_DIR:-$root/.eos}"
mkdir -p "$EOS_DIR"

exec uv run --project "$eos_src" python -m akkudoktoreos.server.eos \
  --host 127.0.0.1 --port "${EOS_PORT:-8503}" --startup_eosdash "${EOS_DASH:-false}" "$@"
