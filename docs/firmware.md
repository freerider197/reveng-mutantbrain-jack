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

> **Confirmed for the Hexinverter edition:** its official firmware is
> byte-identical to CV.OCD releases (see below). The Erica Synths edition is a
> redesign ("slightly different hardware and firmware", with no updates).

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
| Original Hexinverter | yes: hold the button at power-up; the top two LEDs light | **Yes, over MIDI.** Confirmed: the official files use the CV.OCD bootloader format. Any build that stays below 0x1E20 can be flashed. |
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

## Bootloader (source: [hotchk155/MIDI-Bootloader](https://github.com/hotchk155/MIDI-Bootloader), `PIC16F1825/`)

- **Location:** 0x1E20–0x1FFF. It keeps its own reset vector and moves the
  app's words 0–3 to 0x1E21. **App code must end below 0x1E20** (7712
  words). `fwsyx.py encode` refuses anything that crosses that line.
- **Entry:** hold the button (RC3) at power-up.
- **No flow control:** writing a flash row stalls the CPU for a few ms, so
  leave about 100 ms between messages.
- **Stray bytes break the upload.** Only `FE` (active sensing) is ignored.
  A MIDI clock `F8` from the Octatrack breaks the framing, so **disconnect
  everything else from that MIDI line while flashing.**
- **LEDs:** success = LED1 and LED2 blink alternately. Error = LED2 blinks
  N times:
  - 2 = bad header or end byte
  - 3 = wrong sequence number
  - 4 = tried to write into the bootloader
- **Converter source:** `hex2syx.exe` is [hotchk155/HexToSyx](https://github.com/hotchk155/HexToSyx).
  `0x12` is CV.OCD's product ID, and the tool lists no Mutant Brain ID.

## Mutant Brain firmware (Hexinverter edition): identical to CV.OCD

Both official Mutant Brain firmware files are **byte-identical** (same
SHA-256) to public CV.OCD releases:

| Mutant Brain file | = CV.OCD file | sha256 (first 16) |
|---|---|---|
| `SHIPPING_FIRMWARE_MutantBrain_v400.syx` | `cvocd_rev4.0.syx` (= 3.1beta) | `3e821e201d9b0bf6` |
| `BETA_FIRMWARE_MutantBrain_v420.syx` | `cvocd_rev4.2beta.syx` = `cvocd_rev5.0.syx` | `35773f48a55126cf` |

What this means:
- **Same everything.** Same bootloader, same `F0 00 7F 12` update format,
  same pin mapping, and the DAC is at `0x60`. So use the **non-A6** CV.OCD
  builds.
- **Exact source of v4.20:** `vendor/cvocd.a/firmware/SourceImages/VERSION_5_RELEASE/`.
- **Newer firmware for your unit:**

  | Version | Date | What's new |
  |---|---|---|
  | CV.OCD 5.1 beta | Feb 2019 | – |
  | CV.OCD 5.2 beta | Jun 2019 | paraphonic chord note |
  | CV.OCD 5.3 | Feb 2026 | chord-mode rework, tested on hardware |
  | XC8 port (`firmware_xc8/`, source only) | 2026 | CV slew and glide |

  File for your unit: `vendor/cvocd.a/firmware/Release/Current/cvocd_rev5.3.syx`
  (not `.A6`).
- **v4.20 features:** calibration (`62`/`63`), save (`64`), 0–8 V ranges,
  live NRPN control. Paraphonic note priority (`0c`/`0d`) needs 5.2 or
  later.
- **Upgrading doesn't speed things up.** Simulated, 5.3 is about 0.1–0.4 ms
  *slower* than 4.x (see latency.md).
- After any firmware change, **resend your patch**: newer firmware may
  invalidate the stored one.

Check any file:
```
python3 tools/fwsyx.py info fw.syx
python3 tools/fwsyx.py diff fw.syx vendor/cvocd.a/firmware/Release/Archive/cvocd_rev5.0.syx
python3 tools/fwsyx.py decode fw.syx fw.hex    # adds the bootloader's config words, so gpsim can run it
python3 tools/sim/mbsim.py --hex fw.hex
```

## Toolchain (to rebuild from source)

| Option | Status |
|---|---|
| **XC8 v4.00** (Microchip, free, all optimisations since 4.00; macOS, Linux, Windows) | **Best option.** hotchk155 ported CV.OCD to XC8 in Feb 2026: `vendor/cvocd.a/firmware_xc8/` (`-mcpu=16F1825 -O2`). It adds CV slew and glide (note priority 4 = glide). For the bootloader, add `-mrom=0-1E1F`. Code space is tight: about 7.5K of 7.7K words. |
| BoostC 8.01 (SourceBoost, free since 2020) | Windows only (Wine untested). This is what the original releases were built with. |
| SDCC 4.6.0 official build | Has PIC14 and `pic16f1825.h` (`--use-non-free`), but PIC support is unmaintained and the BoostC syntax would need porting. The Ubuntu package has no PIC support at all. |

Workflow:
1. Build with XC8 → `.hex`.
2. `tools/sim/mbsim.py --hex` → check the timing.
3. `tools/fwsyx.py encode` → `.syx`.
4. Flash using the bootloader steps above.
