#!/usr/bin/env python3
"""
octa_replay.py - replay the MIDI stream captured from the Octatrack OS in the
octabam emulator (tests/octa_run/octa_steps.json, by octa_order.py) into the
Mutant Brain firmware in gpsim, with the real cable timing (31250 baud,
bytes back to back), and time every gate from the first byte of its step.

usage: octa_replay.py REF.hex DUT.hex
"""
import json
import pathlib
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools/sim"))
sys.path.insert(0, str(HERE.parent / "tools"))
import mbsim   # noqa: E402
import mbsyx   # noqa: E402

MS = 4000
NAMES = {1: "voice", 4: "clock", 5: "kick", 6: "snare", 7: "hat"}
CFG = json.loads((HERE.parent / "examples/ot_4drums_3voices.json").read_text())
CFG["gates"]["4"]["ticks"] = 6          # 1/16 clock, as used live


def patch(hold):
    cfg = json.loads(json.dumps(CFG))
    if hold is not None:
        cfg["global"]["align_hold_ms"] = hold
    return list(mbsyx.to_syx(mbsyx.build_frames(cfg)))


RUN = {"st": 0}


def note_ons(bs):
    """count note-ons (vel > 0) in a burst, following running status (carried across bursts)"""
    st, n, i = RUN["st"], 0, 0
    while i < len(bs):
        b = bs[i]
        if b >= 0xF8:
            i += 1
            continue
        if b & 0x80:
            st = b
            i += 1
            continue
        if st & 0xF0 in (0x80, 0x90) and i + 1 < len(bs):
            if st & 0xF0 == 0x90 and bs[i + 1]:
                n += 1
            i += 2
        else:
            i += 1
    RUN["st"] = st
    return n


def main():
    steps = json.load(open(HERE / "octa_run/octa_steps.json"))
    fa = next(i for i, s in enumerate(steps) if 0xFA in s["bytes"])
    steps = steps[fa:]
    t0 = steps[0]["ms"]
    start = 1500 * MS
    ev = [("-p", 20 * MS, None)] + [("b", start + int((s["ms"] - t0) * MS), s["bytes"]) for s in steps]
    end = ev[-1][1] + 100 * MS
    play = [(start + int((s["ms"] - t0) * MS), s["bytes"]) for s in steps if note_ons(s["bytes"])]
    for name, fw, hold in (("v4.20", sys.argv[1], None), ("MB-ALIGN hold 3.4", sys.argv[2], 3.4),
                           ("MB-ALIGN hold 4.5", sys.argv[2], 4.5)):
        ev[0] = ("-p", 20 * MS, patch(hold))
        loads, _ = mbsim.simulate(fw, ev, end)
        kinds = {}
        for c, bs in play:
            r = {g: (x - c) / MS for g, x in rises_after(loads, c).items() if g in NAMES}
            key = " ".join(f"{b:02X}" for b in bs)
            kinds.setdefault(key, []).append(r)
        print(f"\n{name}")
        allspread = []
        for key, reps in kinds.items():
            gates = sorted({g for r in reps for g in r})
            mean = {g: statistics.mean(r[g] for r in reps if g in r) for g in gates}
            sp = max(max(r.values()) - min(r.values()) for r in reps if r)
            allspread.append(sp)
            print(f"  {key:26s} x{len(reps):2d}  " + "  ".join(f"{NAMES[g]} {mean[g]:.2f}" for g in gates)
                  + f"   spread {sp:.2f} ms")
        offs = [v for reps in kinds.values() for r in reps for v in r.values()]
        print(f"  all gates: {min(offs):.2f} .. {max(offs):.2f} ms after the step's first byte "
              f"(wobble {max(offs) - min(offs):.2f} ms)")


def rises_after(loads, c):
    prev = 0
    for cc, w in loads:
        if cc >= c:
            break
        prev = w
    out = {}
    for cc, w in loads:
        if cc < c:
            continue
        if cc > c + 15 * MS:
            break
        for g, b in enumerate(mbsim.GATE_BITS):
            if g + 1 not in out and (w & b) and not (prev & b):
                out[g + 1] = cc
        prev = w
    return out


if __name__ == "__main__":
    main()
