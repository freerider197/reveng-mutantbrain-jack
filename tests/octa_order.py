#!/usr/bin/env python3
"""
octa_order.py - what the real Octatrack OS (1.40C, or a remix image) sends on
MIDI OUT for each sequencer step, captured in the octabam ColdFire emulator
(github.com/sambanks/octabam, the user's fork freerider197/octabam).

Project (made by the firmware itself, modules/rand-seq/tests/make_project.py),
patched after load by pokes (addresses: octabam docs/firmware/MIDI_TRACKS.md,
STEP_LOCKS.md, MIDI_SCENES.md):
  MIDI T1 ch10 note 36 kick  : steps 1 5 9 13
  MIDI T2 ch10 note 38 snare : steps 5 13
  MIDI T3 ch10 note 42 hat   : steps 1 3 5 7 9 11 13 15
  MIDI T4 ch1  note 60 voice : steps 1 9
  CLOCK SEND + TRANSPORT SEND on, tracks unmuted.

The emulated UART has no baud pacing, so this gives the firmware's exact byte
ORDER per step; real cable timing is added later by tools/sim/mbsim.py.

usage: octa_order.py OCTABAM_DIR [IMAGE] [--tracks TRACKS.json] [--out STEPS.json]
  TRACKS.json: [[channel, note, [steps...]], ...] for MIDI T1, T2, ... (max 7; T8 stays empty)
  default out: tests/octa_run/octa_steps.json
"""
import json
import pathlib
import shutil
import subprocess
import sys

ARGS, OPT = [], {}
_a = sys.argv[1:]
while _a:
    x = _a.pop(0)
    if x.startswith("--"):
        OPT[x[2:]] = _a.pop(0)
    else:
        ARGS.append(x)
OB = pathlib.Path(ARGS[0]).resolve()
IMG = pathlib.Path(ARGS[1]).resolve() if len(ARGS) > 1 else OB / "out/raw/section_3_MAIN_OS.bin"
EMU = OB / "out/emu/ot_emu"
CARD = OB / "out/rand-seq-tests/rig.img"
OUT = pathlib.Path(__file__).resolve().parent / "octa_run"

B = 0x400e21e0          # bank 1 RAM blob
CS1 = 0x1001614e        # battery-backed copy of the current bank's patterns
MREC, MSTR = 0x48d0, 0x8b0
PART1, PSETUP = 0x8f162, 0x8f262
LIVE = 0x46c76dc0
TRACKS = [  # (channel, note, steps)
    (10, 36, [1, 5, 9, 13]),
    (10, 38, [5, 13]),
    (10, 42, [1, 3, 5, 7, 9, 11, 13, 15]),
    (1, 60, [1, 9]),
]
if "tracks" in OPT:
    TRACKS = [tuple(t) for t in json.load(open(OPT["tracks"]))]
    assert len(TRACKS) <= 7, "T8 must stay empty (it is the selected track)"
FR_MS = 16 / 44100 * 1000


def pokes():
    p = [(0x8000000c, 0), (0x8000000d, 0), (0x8000000e, 0), (0x8000000f, 0), (0x46c78d6a, 0),
         (0x80000028, 0x02), (0x8000002a, 0x01)]
    for t, (ch, note, steps) in enumerate(TRACKS):
        p += [(B + PART1 + t * 0x20, note), (LIVE + t * 0x44, note),
              (B + PSETUP + t * 0x24, ch), (LIVE + t * 0x44 + 0x20, ch)]
        mask = sum(1 << (s - 1) for s in steps)
        for base in (B, CS1):
            rec = base + MREC + t * MSTR
            for i in range(8):
                p.append((rec + i, (mask >> (8 * (7 - i))) & 0xFF))
    return p


def main():
    OUT.mkdir(exist_ok=True)
    shutil.copy2(CARD, OUT / "card.img")
    keys = [(300, "key 0x31 down"), (100, "key 0x31 up"),       # date dialog: YES
            (600, "key 0x35 down"), (100, "key 0x35 up"),       # MIDI mode
            (400, "key 0x17 down"), (100, "key 0x17 up"),       # select T8 (empty)
            (600, "key 0x28 down"), (100, "key 0x28 up"),       # PLAY
            (4500, "key 0x27 down"), (100, "key 0x27 up"),      # STOP after ~2 bars
            (800, "quit")]
    t, lines = 0, []
    for gap, l in keys:
        t += gap
        lines.append(f"{t} {l}")
    (OUT / "s.txt").write_text("\n".join(lines) + "\n")
    poke = ";".join(f"{a:#x}={v:#x}" for a, v in pokes())
    cmd = [str(EMU), "--image", str(IMG), "--card", str(OUT / "card.img"), "--set", "OCTABAM", "--project", "RIG",
           "--load-ms", "90000", "--poke", poke, "--live-script", str(OUT / "s.txt"),
           "--midi-out", str(OUT / "midi.bin")]
    log = subprocess.run(cmd, capture_output=True, text=True, cwd=OB).stdout
    (OUT / "log.txt").write_text(log)
    if "ended on quit" not in log:
        sys.exit("emulator run failed:\n" + log[-2000:])
    rows = []
    for line in (OUT / "midi.bin.frames").read_text().splitlines():
        f, *hx = line.split()
        rows.append((int(f), [int(h, 16) for h in hx]))
    # group bytes into bursts (frames closer than ~1 ms belong together)
    bursts = []
    for f, bs in rows:
        if bursts and f - bursts[-1][1] <= 3:
            bursts[-1][1] = f
            bursts[-1][2].extend(bs)
        else:
            bursts.append([f, f, list(bs)])
    print(f"{len(bursts)} bursts on MIDI OUT; frame = {FR_MS:.3f} ms")
    for f0, f1, bs in bursts[:40]:
        print(f"  {f0 * FR_MS:9.2f} ms  {' '.join(f'{b:02X}' for b in bs)}")
    json.dump([{"ms": round(f0 * FR_MS, 3), "bytes": bs} for f0, f1, bs in bursts],
              open(OPT.get("out", OUT / "octa_steps.json"), "w"), indent=0)


if __name__ == "__main__":
    main()
