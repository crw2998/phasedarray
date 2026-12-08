#!/bin/bash
# Build pacal-server (static, musl) and publish it as the microvms app
# phasedarray-cal (/mnt/agent/apps/phasedarray-cal/). With --restart, cycle
# the running instance so it picks up the new binary (about a minute of
# downtime; the apps skill's "Restarting without platform credentials").
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
name=${APP_NAME:-phasedarray-cal}
dest=/mnt/agent/apps/$name
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-/root/cargo-target/pacal}
export PATH="$HOME/.cargo/bin:$PATH"
cd "$here/.."
CC_x86_64_unknown_linux_musl=musl-gcc cargo +stable build --release -j 2 --target x86_64-unknown-linux-musl -p pacal-server
bin=$CARGO_TARGET_DIR/x86_64-unknown-linux-musl/release/pacal-server
mkdir -p "$dest"
had_app=0; [ -f "$dest/app.json" ] && had_app=1
# An invalid app.json holds the controller on the last good config while copying.
printf 'hold\n' > "$dest/app.json"
cp "$bin" "$dest/pacal-server.new" && mv -f "$dest/pacal-server.new" "$dest/pacal-server"
cp "$here/entrypoint" "$dest/entrypoint" && chmod +x "$dest/entrypoint" "$dest/pacal-server"
# Prebuilt firmware images, if built (FW_IMAGES=dir with pacal-firmware-merged.bin etc.).
if [ -n "${FW_IMAGES:-}" ] && [ -f "$FW_IMAGES/pacal-firmware-merged.bin" ]; then
  mkdir -p "$dest/firmware"
  cp "$FW_IMAGES"/{pacal-firmware-merged.bin,pacal-firmware.bin,bootloader.bin,partitions.bin,pacal-firmware.elf,SHA256SUMS} "$dest/firmware/"
fi
# The owner's login.east user id (not a secret) for OIDC, if given.
if [ -n "${PACAL_OWNER_ID:-}" ]; then printf '%s\n' "$PACAL_OWNER_ID" > "$dest/allowed-users"; fi
if [ "${1:-}" = "--restart" ] && [ "$had_app" = 1 ]; then
  off="/mnt/agent/apps/.$name-off"
  mv "$dest" "$off"
  echo "waiting for the controller to stop $name..."
  sleep 45
  mv "$off" "$dest"
fi
cp "$here/app.json" "$dest/app.json"
echo "published $dest (sha256 $(sha256sum "$bin" | cut -c1-16)); https://$name.east.colewinstanley.com/healthz"
