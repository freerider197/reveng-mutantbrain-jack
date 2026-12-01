# Handoff (session state, 30 Nov 2026)

## Done
- MB-ALIGN v2 firmware: `firmware/mb-align/`. The release is
  `release/MB-ALIGN_v2.syx` (`tests/RESULTS_MB-ALIGN_v2.txt`,
  `tests/hw_audit.py` PASS vs v4.20). v1 was withdrawn: wrong DAC address
  (A6 from the CV.OCD source; the Mutant Brain uses A0), no CV on hardware.
  The user's choice: hold 3.4 (`examples/jack_OctaPatchV11_hold34.syx`).
- Reproducing the test setup in a fresh container:
  - **XC8 compiler:** `xc8-v4.00-full-install-linux-x64-installer.run` from
    ww1.microchip.com, installed with
    `--mode unattended --prefix /opt/microchip/xc8/v4.00`.
  - **Device pack:** `Microchip.PIC12-16F1xxx_DFP.1.10.270.atpack` from
    packs.download.microchip.com, unzipped to
    `/opt/microchip/dfp/PIC12-16F1xxx_DFP`.
  - **Simulator:** `apt install gpsim gputils`.
  - **Reference firmware:** `mb420.hex` is
    `tools/fwsyx.py decode BETA_FIRMWARE_MutantBrain_v420.syx mb420.hex`
    (or CV.OCD `cvocd_rev5.0.syx`).
  - **Fixed reference:** `refB.hex` is the plain port (commit 290cc94)
    plus the 3 shift fixes plus the stuck-gate fix (see the commit history
    of `firmware/mb-align`).

## Done: real Octatrack MIDI-out byte order (stock 1.40C, octabam emulator)
- `tests/octa_order.py` captures, `tests/octa_steps_stock140C.json` is the capture, `tests/octa_replay.py` replays into gpsim -> `tests/RESULTS_octatrack_replay.txt`.
- Findings: F8 first, then MIDI tracks T1..T8 in order; running status kept across F8; note-offs = note-on vel 0 on the next step.
- Hold 4.5 with the real stream: every gate 4.53-4.54 ms, wobble 0.01 ms (v4.20: 1.0-6.7 ms).
- Done: the user's jack-mix-26 image (an octabam `.RMX` is the raw MAIN OS) and the user's own patch OctaPatchV11: see `tests/RESULTS_octatrack_replay.txt`. Mac setup: `docs/MAC_SETUP.md`.

## Notes from that work
- Emulator: the user's fork `freerider197/octabam`, branch `jack/jack-mix-24`
  (head: jack-mix-26).
  - Build: `make ci-emu` gives `out/emu-ci/ot_emu`.
  - OS: `scripts/fetch-os.sh` (needs www.elektron.se), then `make recon`
    gives `out/raw/section_3_MAIN_OS.bin`. Needs the `binwalk` and `xxd`
    packages.
  - The emulator's UART has no baud pacing: `--midi-out F` gives
    `F.frames` (byte order per frame).
- Template: `modules/rand-seq/tests/rt.py` (scripted keys, MIDI-out
  parse) and `make_project.py` (an empty project made by the firmware).
- MIDI-track trig mask: bank `0x400e21e0` + pattern·`0x8ed8` + `0x48d0`
  + track·`0x8b0`, bytes 0..7 big-endian (bit 0 = step 1); poke the CS1
  copy too (`0x1001614e` + same offsets).
  - Setup: CHAN at `B + 0x8f262 + p*0x18b2 + t*0x24` (0 = off, else ch+1).
  - Clock send: settings `0x80000028` bit 1.
- Next steps:
  1. Run the scenario (kick, snare, hat on ch10 plus a voice on ch1, clock
     on) and record the byte order of each step.
  2. Replay it into `tools/sim/mbsim.py --step` against
     `firmware/mb-align/out/mb_align.hex` at hold 4.5.
