# Patch parameters (complete, from CV.OCD firmware source)

The Mutant Brain patch format is the CV.OCD one. Each 4-byte frame
`obj param valH valL` goes straight into the firmware's `nrpn()` function.
Sources: `cvocd.h`, `global.c`, `stack.c`, `cv.c`, `gate.c` in
[hotchk155/cvocd.a](https://github.com/hotchk155/cvocd.a) (v5.3 source).

**HIDDEN** means the firmware accepts the value but the official editor
never sends it. Mutant Brain firmware **4.00 and 4.20 are byte-identical to
CV.OCD 4.0 and 5.0** (see firmware.md). Everything here works on 4.20
except where a later version is named.

Tool: `tools/mbsyx.py` (build, decode and NRPN output).

## Three ways to send a configuration

| Way | Bytes | Saved? | Side effects |
|---|---|---|---|
| SysEx patch | `F0 00 7F 15` + frames + `F7` | yes, always | Module **freezes ~1 s** (LEDs on), then writes EEPROM and resets all outputs. Don't send while playing. |
| Live NRPN (CC) | CC99=obj, CC98=param, CC6=valH, CC38=valL | no | Applied the moment CC38 arrives. No freeze. Works on **any MIDI channel**. |
| NRPN save | obj `01`, param `64` (100) | writes EEPROM | Saves the current live state. |

> ⚠️ **Gotcha.** CC 6, 38, 98 and 99 are interpreted on every channel. If the
> Octatrack or anything else on that MIDI line sends those CCs (for example
> data entry for another synth), it can silently reconfigure the Mutant Brain.

## Objects

| obj | object |
|---|---|
| `01` | global |
| `0b`–`0e` | note input 1–4 (the firmware calls these note stacks) |
| `15`–`18` | CV A–D |
| `1f`–`2a` | gate 1–12 |

## Global (`01`)

| param | meaning | value |
|---|---|---|
| `02` | default MIDI channel | `00 nn`, where nn = 1–16 |
| `0c` | default trigger length | `01 nn`, where nn = 1–127 ms |
| `64` | **save** current config to EEPROM | any |

## Note inputs (`0b`–`0e`)

| param | meaning | value |
|---|---|---|
| `01` | enable | only an editor flag; the firmware ignores it |
| `02` | channel | `00 nn` = ch nn, `01 00` = omni, `02 00` = global |
| `03` / `04` | lowest / highest note | `00 nn` |
| `05` | min velocity | `00 nn` |
| `07` | pitch bend range | `00 nn` semitones (any 0–127) |
| `08` | note priority | `00`=last, `01`=lowest, `03`=highest, `06`–`08`=cycle 2/3/4, `09`–`0b`=chord 2/3/4, **`0c`=paraphonic**, **`0d`=paraphonic, keep voicing on release**: only in CV.OCD **5.2+** firmware, NOT in Mutant Brain 4.00/4.20 |

On a fresh unit an input listens on ch1 for note 0 only, so a "disabled"
input does nothing.

## CV outputs (`15`–`18`)

| param | meaning | value |
|---|---|---|
| `01` | source | `00 00` off · `0b`–`0e` `01`–`04` = input 1–4, note 1–4 pitch · `0b`–`0e` `14` = input velocity · `02 cc` = CC# · `04 00` = pitch bend · `05 00` = channel aftertouch · `7f 00` = fixed voltage · `14 00` = BPM (removed in CV.OCD v4+; the Mutant Brain editor still offers it) |
| `02` | channel (CC, bend and aftertouch sources) | as for inputs |
| `0e` | transpose | `00 nn`, where 64 = none; any 0–127 = **±64 semitones (HIDDEN beyond ±36)** |
| `0f` | range | `00 v`, v = 0–8 V. **2, 3, 4, 6 and 7 V are HIDDEN** (editor: 1, 5, 8) |
| `10` | pitch scheme | `00`=V/oct, `01`=Hz/V, `02`=1.2V/oct |
| `62` | **calibration scale (HIDDEN)** | 0 = off, else `out = v*(4096+(s-64))/4096` |
| `63` | **calibration offset (HIDDEN)** | `ofs-64` DAC steps (about ±63 × 2 mV) |

## Gate outputs (`1f`–`2a`)

| param | meaning | value |
|---|---|---|
| `01` | source | see the source table below |
| `02` | channel (note and CC sources) | as for inputs |
| `03` / `04` | note / highest note | `04 00` = only the exact note |
| `05` | min velocity | `00 nn` |
| `0b` | clock tick offset | `00 nn`: the counter starts at nn on START, so the pulse lands nn ticks **earlier** in the cycle (whole 24-ppqn ticks only) |
| `0c` | duration | `00 00` gate (held) · `01 nn` trigger nn ms (1–127) · `02 00` global length · `03 00` retrig (gate with a short low gap) |
| `0d` | CC threshold | `00 nn` |

Gate source (`01`):

| valH | source | valL |
|---|---|---|
| `00` | off | – |
| `01` | MIDI note | note number |
| `02` / `03` | CC above / below threshold | CC# |
| `0b`–`0e` | input 1–4 | `00` all notes off · `01`–`04` note 1–4 playing · `05` any note |
| `14` | clock | ticks per pulse, 1–127 (24 = quarter note) |
| `15` | clock, only while running | ticks per pulse |
| `16` | running | – |
| `17` | start (restart) | – |
| `19` | stop | – |
| `1a` | start/stop | – |

There is no source `18` (continue): it is commented out in the source.

## Timing-relevant firmware facts

- Gate output resolution: the trigger **start** fires as soon as the main
  loop has processed the message. The trigger **end** is counted in 1 ms
  timer ticks.
- Gates driven by an input wait for the CV to reach the DAC (I2C at
  200 kHz, about 0.45 ms) so the pitch is settled before the gate opens.
- Raw note, CC and clock gates do not wait for the DAC.
