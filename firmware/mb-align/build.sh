#!/usr/bin/env bash
# Build MB-ALIGN firmware with Microchip XC8 (free, v3.10+/v4.x) for the
# Mutant Brain / CV.OCD bootloader: app must stay below 0x1E20.
set -euo pipefail
cd "$(dirname "$0")"
XC8=${XC8:-xc8-cc}
mkdir -p out
"$XC8" -mcpu=16F1825 -O2 -std=c99 -mno-osccal -mrom=default,-1e20-1fff \
  -Wl,-Map=out/mb_align.map -o out/mb_align.hex cvocd.c cv.c gate.c global.c stack.c storage.c
python3 ../../tools/fwsyx.py encode out/mb_align.hex out/mb_align.syx
python3 ../../tools/fwsyx.py info out/mb_align.syx
