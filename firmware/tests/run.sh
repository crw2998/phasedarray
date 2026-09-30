#!/usr/bin/env bash
set -euo pipefail
D=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
B=$(mktemp /tmp/native-pdm-host.XXXXXX)
trap 'rm -f "$B"' EXIT
cc -std=c11 -Wall -Wextra -Werror -I "$D/stubs" "$D/behavior.c" -o "$B"
"$B"
