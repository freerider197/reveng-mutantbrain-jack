#!/usr/bin/env bash
# Fetch the open CV.OCD source + firmware releases (hotchk155/cvocd.a,
# CC BY-NC-SA 4.0) into vendor/cvocd.a. The Mutant Brain is a licensed
# Eurorack adaptation of the CV.OCD.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p vendor
if [ -d vendor/cvocd.a/.git ]; then
  git -C vendor/cvocd.a pull --ff-only
else
  git clone --depth 1 https://github.com/hotchk155/cvocd.a vendor/cvocd.a
fi
echo "firmware hex : vendor/cvocd.a/firmware/Release/Current/cvocd_rev5.3.A6.hex"
echo "source       : vendor/cvocd.a/firmware/*.c"
