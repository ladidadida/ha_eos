#!/usr/bin/env bash
# Run EOS in Docker (akkudoktor/eos:EOS_VERSION), reachable on 127.0.0.1:EOS_PORT only.
# Data lives in the volume EOS_VOLUME; EOS_FRESH=1 starts without prior data.
set -euo pipefail

version="${EOS_VERSION:-0.4.2}"
port="${EOS_PORT:-8503}"
name="ha-eos-dev-$port"
data=(-v "${EOS_VOLUME:-ha-eos-dev}:/data")
[[ "${EOS_FRESH:-0}" == 1 ]] && data=(-v /data)

exec docker run --rm --name "$name" --read-only --tmpfs /tmp:mode=1777 \
  --user eos --cap-drop ALL --security-opt no-new-privileges \
  -p "127.0.0.1:$port:8503" "${data[@]}" \
  -e TZ="${TZ:-$(timedatectl show -p Timezone --value 2>/dev/null || echo UTC)}" \
  -e EOS_SERVER__HOST=0.0.0.0 -e EOS_SERVER__PORT=8503 \
  -e EOS_SERVER__STARTUP_EOSDASH=false -e EOS_SERVER__MDNS_ENABLED=false \
  "akkudoktor/eos:$version"
