# MB-ALIGN firmware (Mutant Brain / CV.OCD, PIC16F1825)

Based on hotchk155's XC8 port of the CV.OCD firmware (`UPSTREAM_COMMIT`),
licensed CC BY-NC-SA 4.0. Original by Jason Hotchkiss / Sixty Four Pixels.
Changes are marked `MB-ALIGN`.

## What it adds

**Step-aligned output hold** (global param `01 20 00 nn`, nn = 0.1 ms, 0 = off):
- The first MIDI byte after more than 1 ms of silence starts a "step". The
  firmware time-stamps it in 4 µs units.
- Every gate and CV change caused by that step fires at **step + hold**,
  clock gate included, all together.
- The DAC is written 0.6 ms before the fire time, so pitch is settled when
  the gate opens.
- Trigger lengths are counted from the fire time.
- Off (0) means stock behaviour.

## Status

Not yet compiled, simulated or flashed.

## Build / test / flash

```
./build.sh                                   # needs Microchip XC8 (xc8-cc in PATH)
python3 ../../tests/fwtest.py --ref <mb420.hex> --dut out/mb_align.hex
```

To flash:
1. Unplug everything else from the MIDI line.
2. Hold the button at power-up.
3. Send `out/mb_align.syx` with 100 ms between messages.
4. Power-cycle.
5. Resend your patch: the stored patch is reset because the storage layout
   changed.

**Rollback:** flash `BETA_FIRMWARE_MutantBrain_v420.syx` the same way.
