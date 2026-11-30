# Octatrack → Mutant Brain → modular → Octatrack latency

**Short answer:** yes, the modular is late. Expect roughly **3–8 ms** in total.
That's audible as a flam on drums. It comes from four places, and each one
can be measured and reduced.

## 1. Latency budget

| Stage | Typical | Source |
|---|---|---|
| Octatrack sequencer → MIDI byte out | unknown offset; MIDI note jitter about 0.4 ms (Innerclock Litmus). One user measured 1–5 ms against an E-RM Multiclock with heavy MIDI traffic. | forum [1] |
| MIDI wire, note-on | **0.96 ms** (0.64 ms with running status) | MIDI spec: 320 µs per byte |
| Each extra message on the same step | +0.64–0.96 ms (messages go out one after another) | MIDI spec |
| Mutant Brain firmware, clock → gate | **~0.8 ms** (+0.32 ms wire) | simulated, below |
| Mutant Brain firmware, note → gate, lean patch | **~1.0 ms** | simulated |
| Mutant Brain firmware, note → gate, busy patch | **~3.2 ms** | simulated; matches the maker's "~4 ms" total [2] |
| Firmware jitter | ±0.03 ms typical, rare outliers to about +1.8 ms | simulated |
| Module response (envelope, VCA) | 0–1 ms for drums; more with slow attack | – |
| Octatrack input → output | DIR about 1 ms · Thru/Pickup machines about 3–3.8 ms | user loopback measurements [3] |

User measurements of a Mutant Brain or CV.OCD against Elektron internal
sounds: 4 ms, 6 ms and 7 ms [4]. These match the table.

## 2. What happens inside the Mutant Brain (measured in a simulator)

`tools/sim/mbsim.py` runs the real CV.OCD v5.3 firmware binary in the
**gpsim** PIC16F1825 simulator. It feeds MIDI bit-by-bit into the UART pin
and times the gate shift-register latch, to the instruction cycle (0.25 µs).

```
patch                     event                    wire     firmware   total
lean (1 clock + 1 note)   clock tick → gate        0.32 ms  0.85 ms    1.17 ms
                          note → gate              0.96 ms  1.01 ms    1.97 ms
busy (input omni, CV,     clock tick → gate        0.32 ms  0.80 ms    1.12 ms
 4 gates)                 note → raw note gate     0.96 ms  3.23 ms    4.19 ms
                          note → input gate (+DAC) 0.96 ms  3.66 ms    4.62 ms
```

**Your real firmware** (Mutant Brain 4.00/4.20, simulated):
- built-in busy patch: note → gate **3.7–3.8 ms**, input gate 4.2 ms,
  clock 1.0 ms
- factory default patch: drum gate (ch10) **2.04 ms**, input gate 4.2 ms
- CV.OCD 5.3 is about 0.1–0.4 ms slower (it has more features)

Factory default patch on CV.OCD 5.3 (from the official Erica patch pack):
- drum gates 5–12 (channel 10): **about 2.2 ms**
- gates 1–4, which follow note inputs 1–4: **about 4.6 ms**

**Why so slow?** The PIC16 has no hardware multiplier. On every MIDI
message the firmware loops over all 12 gates and all 4 CVs, and each loop
step calls a software 8-bit multiply (about 110 cycles) to index a config
struct. A note that lands in an input set to **omni** also runs the
note-input, CV and DAC code before the raw-note gates are even checked.

**Consequence:** your patch matters. Don't let a note input (omni or a wide
note range) catch your drum notes.

Also, loading a SysEx patch freezes the module for about 1 s, then writes
EEPROM. Never send a patch while playing.

## 3. Fixes, cheapest first

1. **Lean patch.** Put drum gates on *MIDI note* sources (`01 nn`) on their
   own channel. Restrict every note input to a channel and note range that
   doesn't overlap the drums. Simulated gain: about 2.2 ms.
2. **Less MIDI traffic on that DIN port.**
   - Set Octatrack AUDIO NOTE OUT / AUDIO CC OUT to INT.
   - Turn off unused MIDI tracks, LFOs to CC, and the crossfader CC.
   - Avoid several notes on the same step if one hit must be tight. The
     4th note of a chord leaves about 3 ms after the 1st.
3. **Monitor through DIR**, not a Thru machine. That's about 1 ms instead
   of about 3.8 ms.
4. **Octatrack negative micro timing** on the MIDI trigs.
   - 1 tick = 1/384 note = **625/BPM ms**, which is 5.2 ms at 120 BPM.
   - With the MIDI track at 2x scale a tick is about 2.6 ms, but the
     track's steps run twice as fast, so program it accordingly.
   - Hold several trigs to shift them together.
   - Catch: a negatively shifted trig on step 1 is skipped on the first
     pass after PLAY.
5. **Delay the Octatrack side instead**: positive micro timing on the audio
   tracks. This needs no first-step workaround.
6. **Firmware changes** (see [firmware.md](firmware.md)):
   - Optimised event loops: estimated under 0.3 ms instead of 1–3 ms.
   - 400 kHz DAC bus: −0.16 ms on input gates. A binary patch is ready but
     the gain is tiny.
   - A **predictive "clock nudge"**: measure the tick period and fire clock
     gates N ms *before* the next expected tick. This is the only way to be
     earlier than the MIDI itself, and only works at a steady tempo.

## 4. Measure your own rig (about 15 minutes)

You need the Octatrack, the Mutant Brain, and any stereo recorder (audio
interface, Zoom, phone with an interface).

1. Make the click sample and load it into the Octatrack:
   `python3 tools/latency.py click click.wav`
2. Octatrack, one pattern at 120 BPM:
   - **T1 (audio)**: plays `click.wav` on steps 1, 5, 9, 13. Pan hard left.
   - **T9 (MIDI)**: sends a note on the same steps to the Mutant Brain gate
     you want to test.
3. **Gate only** (isolates the MIDI + Mutant Brain part): patch that gate
   output → attenuator (about 0.5 V) → Octatrack input A. Monitor input A
   through DIR, panned hard right.
4. **Full path**: patch your drum module's audio into input A instead.
5. Record the Octatrack main L/R for about 30 s, then run:
   ```
   python3 tools/latency.py analyze take.wav --bpm 120
   ```
   It prints the delay of every hit, the mean, median and jitter, and how
   many micro-timing ticks to dial in.
6. To check a patch change: simulate it first with
   `python3 tools/sim/mbsim.py --hex <fw.hex> --patch your.syx --note 36 --channel 10`,
   then confirm with steps 1–5.

Steps 3 and 4 differ only by the module's own response, so you can see
exactly where the time goes.

## Sources

[1] Octatrack MIDI timing: https://www.elektronauts.com/t/jitter-delay-from-ot-midi-out/159722 ,
https://www.elektronauts.com/t/md-timing-vs-octatrack/30785 , https://www.innerclocksystems.com/litmus
[2] CV.OCD maker's figure (second-hand): https://www.modwiggler.com/forum/viewtopic.php?t=181064&start=25
[3] Octatrack audio latency: https://www.elektronauts.com/t/octatrack-performance-phasing/185049?page=2 ,
https://www.elektronauts.com/t/octatrack-latency/186970 , https://www.elektronauts.com/t/octatrack-input-latency/160569
[4] https://www.elektronauts.com/t/latency-offset-trick-dt/158100 ,
https://www.modwiggler.com/forum/viewtopic.php?t=233441 , https://www.elektronauts.com/t/cv-ocd-vs-mutant-brain-vs/180224
Micro timing: https://www.elektronauts.com/t/ot-microtiming/94277 ,
https://www.elektronauts.com/t/a-marginal-observation-on-1st-trcs-microtiming/181024
