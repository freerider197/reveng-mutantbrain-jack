# reverse engineering hexinverter mutant brain

the [mutant brain by hexinverter][hi-mb] is
an neat little MIDI breakout module, capable of 4 cv and 12 gate outputs, all
individually configurable.

the module is configured, primarily by uploading MIDI System Exclusive Messages
(SysEx) files to the module via the 5pin DIN connector. these files follow a
specific format, defined by hexinverter. these files can be generated with the
online [tool][config-tool].

beyond the [user manual][user-manual], which provides a fairly detailed outline
of the effective behavior with configuration, there isn't a whole lot of
documentation on the SysEx specification.

this repo is an effort to reverse the structure, with the goal to define enough
of the format to write configurations via custom software.

## results

- there are many example config mappings in [maps](maps/).
- the findings of comparison and reveng efforts are loosely laid out in [findings.md](findings.md)


[hi-mb]: https://www.hexinverter.net/mutant-brain/
[config-tool]: http://mutantbrainsurgery.hexinverter.net
[user-manual]: https://www.hexinverter.net/s/hexinverter_MUTANT-BRAIN_usermanual_v100.pdf

## toolkit (2026 update)

**MB-ALIGN firmware** (clock and trigs of a step output together, fixed delay):
[firmware/mb-align/README.md](firmware/mb-align/README.md). Flash
`firmware/mb-align/release/MB-ALIGN_v2.syx`, then send your patch with a hold
(`examples/jack_OctaPatchV11_hold34.syx`). Mac setup: [docs/MAC_SETUP.md](docs/MAC_SETUP.md).

The Mutant Brain is a licensed Eurorack adaptation of the open-source
**CV.OCD** (Sixty Four Pixels, [hotchk155/cvocd.a](https://github.com/hotchk155/cvocd.a)):
PIC16F1825 @ 16 MHz, MCP4728 DAC. Same SysEx header (`F0 00 7F 15`), same parameter IDs.

| doc | what |
|---|---|
| [docs/parameters.md](docs/parameters.md) | every parameter from the firmware source, incl. hidden ones and live NRPN |
| [docs/latency.md](docs/latency.md) | Octatrack → Mutant Brain → modular latency: budget, simulation, fixes, how to measure |
| [docs/firmware.md](docs/firmware.md) | firmware update format, flashing, simulator, toolchain, tweaks |

| tool | what |
|---|---|
| `tools/mbsyx.py` | build patches from JSON, decode `.syx`, export live NRPN as `.mid` |
| `tools/fwsyx.py` | firmware `.syx` ⇄ `.hex`, verify, diff, binary tweaks, paced send |
| `tools/sim/mbsim.py` | run the firmware in the gpsim simulator, measure MIDI→gate µs |
| `tools/latency.py` | measure real latency from a stereo recording |
| `tools/get_cvocd.sh` | fetch CV.OCD source + firmware into `vendor/` |

Quick start:

```
sudo apt install gpsim            # Linux (simulator only needed for mbsim.py)
tools/get_cvocd.sh
python3 tools/mbsyx.py decode "maps/in1 default.syx"
python3 tools/sim/mbsim.py --hex vendor/cvocd.a/firmware/Release/Current/cvocd_rev5.3.A6.hex
python3 tools/latency.py selftest
```
