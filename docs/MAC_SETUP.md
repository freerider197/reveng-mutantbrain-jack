# Mac setup (Apple Silicon)

Layout:
```
ModularStuff/
  Hexinverter Mutant/
    *.syx                        firmware and patch files
    reveng-mutantbrain-jack/     this project (git)
      .venv/                     python: mido + python-rtmidi
  Octatrack Alternrative Firmware/
    octabam-2.11/                octabam (jack-mix-26): out/emu/ot_emu, out/JACK-MIX-26 26.RMX
```

Once:
```
brew install gpsim
cd "Hexinverter Mutant/reveng-mutantbrain-jack"
python3 -m venv .venv && .venv/bin/pip install mido python-rtmidi
.venv/bin/python tools/fwsyx.py decode ../BETA_FIRMWARE_MutantBrain_v420.syx tests/octa_run/mb420.hex
```
In octabam-2.11: `.venv/bin/python3 modules/rand-seq/tests/make_project.py` (test card).

Homebrew's gpsim has no loadable module library; `tools/sim/mbsim.py` builds
`tools/sim/macos/libgpsim_modules.dylib.0` from Homebrew's static one the first
time (needs the Xcode command line tools).

A `.RMX` from octabam is the raw MAIN OS, so `ot_emu --image` takes it directly.

Test your patch on your remix:
```
OB="../../Octatrack Alternrative Firmware/octabam-2.11"
.venv/bin/python tests/octa_order.py "$OB" "$OB/out/JACK-MIX-26 26.RMX" --tracks tests/octa_tracks_jack.json --out tests/octa_run/steps.json
.venv/bin/python tests/octa_mypatch.py tests/octa_run/steps.json examples/jack_OctaPatchV11.syx tests/octa_run/mb420.hex tests/ref/cvocd50_fixed.hex firmware/mb-align/release/MB-ALIGN_v1.hex --holds 3.4,4.5
```
Rebuilding the firmware needs XC8 v4.00 + the PIC12-16F1xxx DFP (not installed).
