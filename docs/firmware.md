# Firmware: format, flashing, simulator, tweaking

## Hardware (CV.OCD, which the Mutant Brain adapts under licence)

| Part | Detail |
|---|---|
| MCU | **PIC16F1825**, internal oscillator 16 MHz (4 MIPS), 8K words flash, 256 B EEPROM |
| DAC | **MCP4728** quad 12-bit on I2C (address `0x60`, or `0x66` in the "A6" builds), internal vref ×2 |
| Gates | 2 × 8-bit shift registers, bit-banged: RA0/RA1 data, RA4 clock, RA5 latch |
| MIDI | UART RX on RC5, 31250 baud, interrupt-driven 64-byte ring buffer |
| UI | button on RC3, LEDs on RA2 / RC2 |
| Compiler | SourceBoost **BoostC** (`firmware/cvocd.__c`: `Target=PIC16F1825`) |

> Not yet confirmed on your unit. Open the module and read the chip. The
> Erica Synths edition is a redesign ("slightly different hardware and
> firmware", with no firmware updates).

## Firmware update SysEx format (decoded and verified)

```
F0 00 7F 12 <seq> <64 bytes = 32 words> F7      70 bytes per message
  word w (14 bit) -> (w >> 7), (w & 0x7F)       high 7 bits first
  seq = 1..127, then wraps to 1                 contiguous from address 0x0000
F0 00 7F 12 00 <64 x 00> F7                     end marker
```

- There's no checksum, and config words are not sent. Release files are
  about 237 messages (about 7.5K words, 16.6 KB).
- Send with **about 100 ms between messages** (Mutant Brain manual).
- Proof: `tools/fwsyx.py verify` matches `cvocd_rev5.3.syx` against the
  `.hex` word for word (the only 3 differences are the DAC address constant
  `0x60`/`0x66`). Decode followed by encode gives a **byte-identical**
  `cvocd_rev5.3.A6.syx`. All 26 archived releases parse cleanly.

```
python3 tools/fwsyx.py info    fw.syx
python3 tools/fwsyx.py decode  fw.syx fw.hex
python3 tools/fwsyx.py encode  fw.hex fw.syx
python3 tools/fwsyx.py diff    a.syx b.hex
python3 tools/fwsyx.py send    fw.syx --port "Your MIDI interface" --gap 0.1
```

`send` needs `pip install mido python-rtmidi`. It's untested on hardware.
Alternatives: SysEx Librarian (macOS) or MIDI-OX (Windows), with a 100 ms
delay between buffers.

## Flashing your own interface: how far can you go?

| Unit | Update mode | Your own firmware |
|---|---|---|
| Original Hexinverter | yes: hold the button at power-up; the top two LEDs light | Probably over MIDI, with this tool, **if** its bootloader uses the CV.OCD format. Check by running `fwsyx.py info` on an official Mutant Brain firmware `.syx`. |
| Erica Synths edition | no updates | Only with a PIC programmer (PICkit 4/5, MPLAB SNAP) on the ICSP pins. That erases the factory firmware, which you probably can't back up (code protection). |

Recovery: the manual says an interrupted upload leaves update mode
reachable, so you can re-flash. A programmer can always recover a PIC as
long as the ICSP pins are reachable.

Rules before flashing anything:

1. Confirm the chip is a PIC16F1825.
2. Confirm the pin mapping matches (LEDs, button, shift register, DAC
   address).
3. Keep the official firmware file to roll back.

## Simulator ("emulator")

**gpsim** simulates the PIC16F1825. `tools/sim/mbsim.py` runs any firmware
`.hex` with:
- MIDI bit timing on the UART pin
- I2C pull-ups so the DAC writes complete
- decoding of the shift-register loads into gate states

It prints MIDI→gate times in µs. This lets you test a modified firmware's
timing before it ever touches the module.

```
python3 tools/sim/mbsim.py --hex fw.hex                     # built-in test patch
python3 tools/sim/mbsim.py --hex fw.hex --patch my.syx --note 36 --channel 10
python3 tools/sim/mbsim.py --hex fw.hex --keep out/         # keep the gpsim log
```

## What can be tweaked

**Without a compiler** (binary patches, `tools/fwsyx.py patch`):

| Tweak | Effect | Status |
|---|---|---|
| `--i2c400` | DAC I2C 200 → 400 kHz; input-driven gates about 0.16 ms sooner | done, simulated |
| other constants (default gate length, LED times, clock divider default) | small behaviour changes | find the pattern, add it to `TWEAKS` |

**With a rebuilt firmware** (the C source is open, CC BY-NC-SA: personal
and non-commercial use is fine):

| Idea | Expected gain | Where |
|---|---|---|
| Iterate gates and CVs with pointers instead of `array[i]` (removes software multiply calls) | note → gate about 1–3 ms down to under 0.3 ms | `gate.c`, `cv.c`, `stack.c` loops |
| Handle raw-note and clock gates **before** note-input and CV maths | drum trigs no longer wait for CV processing | `cvocd.c` main loop |
| Skip gates and CVs whose mode can't match (mode bitmasks) | less work per message | `gate_*`, `cv_*` |
| **Predictive clock nudge**: measure the tick period, fire clock gates N ms early | can be *earlier* than MIDI; compensates the whole chain | new code in `gate.c` (tick timer, 1 ms or finer) |
| Per-gate delay (0–20 ms) | delay single gates to line up modules | `gate_run` uses the 1 ms tick; finer needs a timer |
| Sub-ms trigger lengths, swing per gate, ratchets, probability | new features | `gate.c` |
| Disable NRPN-on-any-channel | protects against stray CC 6/38/98/99 | `cvocd.c` CC handler |

Toolchain for rebuilding: see the toolchain section below.

## Toolchain

See the section appended after research completes.
