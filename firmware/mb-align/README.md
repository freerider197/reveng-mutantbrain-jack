# MB-ALIGN firmware (Mutant Brain / CV.OCD, PIC16F1825)

Your Mutant Brain v4.20 firmware (= CV.OCD 5.0, by Jason Hotchkiss / Sixty
Four Pixels, CC BY-NC-SA 4.0), ported from BoostC to XC8, with these changes
marked `MB-ALIGN`:

| Change | What it does |
|---|---|
| **Aligned hold** (`01 20 00 nn`, nn = 0.1 ms, 0 = off) | The first MIDI byte after more than 1 ms of silence starts a "step". Every gate and CV of that step, clock included, is output together at step + hold, using a hardware compare interrupt. Up to 4 held steps are queued. Pitch goes to the DAC 0.6 ms before the gate opens. A gate whose pitch arrives too late opens right after its DAC write; the others stay on time. |
| Faster processing | Pointer loops and per-event gate lists instead of index multiplies; exact shift-based divide by 12. A voice note takes about 0.9 ms (v4.20: about 2.9 ms); a drum note about 0.45 ms (v4.20: about 1.1 ms). Results are bit-identical. |
| **Bug fix: stuck gates** | v4.20 left a voice gate stuck on when the note-off came while its CV was still being written (60 of 60 times in test T9). Now fixed, as in later CV.OCD. |
| Tighter trigger lengths | A 10 ms trigger is 9.8–12.9 ms (v4.20: 9.4–15.3 ms under load). |

Hold off behaves like v4.20 (each output fires as soon as it can), only
faster, plus the bug fix. On your Octatrack replay, hold off: 0.6–5.6 ms,
mean 2.3–2.6 ms (v4.20: 1.0–9.6 ms, mean 3.5–4.5 ms). To turn the hold off,
send `examples/jack_OctaPatchV11_hold0.syx`. Your plain patch does not reset
a hold that is already stored.

## Measured in the simulator (`tests/RESULTS_MB-ALIGN_v2.txt`)

ms from the step's first MIDI byte. The clock is always on the step.

| Step | v4.20 | hold 3.4 | hold 4.5 |
|---|---|---|---|
| clock + hat | 1.0 / 2.3 | all 3.43 | all 4.53 |
| clock + kick + hat | 1.0 / 2.3 / 3.4 | all 3.44 | all 4.53 |
| clock + kick + snare + hat | 1.0 … 4.5 | 3.43, hat 3.81 | all 4.54 |
| clock + voice + hat | 1.0 / 4.1 / 5.1 | all 3.43 | all 4.53 |
| clock + 3 voices | up to 9 ms | 3.43, 3rd 4.16 | 4.54 … 4.57 |
| clock + kick + voice + hat + voice | 1.0 … 9.1 | 3.43 … 4.94 | all 4.54, 2nd voice 5.11 |

Gates are never early, and jitter between steps is ≤ 0.013 ms on steps that
fit the hold.

**Rule of thumb:**
- hold 3.4 holds clock + 2 notes
- hold 4.5 holds clock + 3 notes, or 4 drum notes with the 4th 0.2 ms late
- a step with more than that fires as soon as it can: late, never early

## Build / test / flash

```
./build.sh                                   # XC8 v4.00 + PIC12-16F1xxx DFP
python3 ../../tests/fwtest.py --ref mb420.hex --ref2 ../../tests/ref/cvocd50_fixed.hex --dut out/mb_align.hex
python3 ../../tests/hw_audit.py mb420.hex out/mb_align.hex ../../examples/jack_OctaPatchV11.syx
```

> **v1 is withdrawn: no CV output on the Mutant Brain.** The CV.OCD 5.0 source
> addresses the DAC at A6 (I2C 0x66); the Mutant Brain's DAC is at A0 (0x60),
> as its v4.20 binary shows. The simulator did not check the address byte.
> v2 uses A0, and `tests/hw_audit.py` now compares every pin, register, DAC
> byte and gate word with the original v4.20 (PASS).

**Flash** `release/MB-ALIGN_v2.syx` (sha256 in `release/SHA256SUMS`):
1. Unplug every other MIDI source. One stray byte breaks the upload.
2. Hold the button at power-up; both top LEDs light.
3. Send the file with 100 ms between messages (SysEx Librarian, or
   `tools/fwsyx.py send`).
4. Success: the LEDs blink alternately. Power-cycle.
5. **Resend your patch** with a hold, e.g. `examples/jack_OctaPatchV11_hold34.syx`
   (your OctaPatchV11 + hold 3.4). The old stored patch is ignored because its
   layout changed.

**Rollback:** flash your `BETA_FIRMWARE_MutantBrain_v420.syx` the same way.

## Not covered by the simulator

Check these on hardware:
- **Real DAC behaviour:** I2C acknowledgements and analog settling.
- Hardware settings (pins, registers, DAC address, gate wiring) are compared
  with the original v4.20 binary by `tests/hw_audit.py`. The Mutant Brain build
  of CV.OCD differs from the public CV.OCD 5.0 source at least in the DAC
  address, so compare against v4.20, never against the source alone.

The simulator (gpsim) has two known faults, worked around here: it lacks RAM
0x638–0x64F, and its UART FIFO duplicates bytes when reads are late.
