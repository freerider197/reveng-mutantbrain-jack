#!/usr/bin/env python3
"""
octa_mypatch.py - replay an Octatrack capture (octa_order.py --tracks ...) into
the firmware in gpsim with YOUR OWN patch .syx, and check:
  timing    every gate rise, from the first byte of its step (v4.20 vs MB-ALIGN)
  pitch     the CV of a voice gate is already final when the gate opens
  function  MB-ALIGN plays the same gates and settles on the same CVs as the
            fixed reference (v4.20 + stuck-gate fix), hold off and on

usage: octa_mypatch.py STEPS.json PATCH.syx V420.hex REF_FIXED.hex DUT.hex
                       [--voices 3:A,6:B,4:C,2:D] [--holds 4.5,5.2]
"""
import json
import statistics
import sys
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools/sim"))
sys.path.insert(0, str(HERE.parent / "tools"))
sys.path.insert(0, str(HERE))
import mbsim   # noqa: E402
import mbsyx   # noqa: E402
from fwtest import edges, cv_at, rises, gate_level   # noqa: E402

MS = 4000
DAC = {"A": 3, "B": 0, "C": 2, "D": 1}     # CV letter -> DAC channel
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
    a = sys.argv[1:]
    voices = {3: "A", 6: "B", 4: "C", 2: "D"}
    holds = [4.5]
    if "--holds" in a:
        i = a.index("--holds")
        holds = [float(x) for x in a[i + 1].split(",")]
        del a[i:i + 2]
    if "--voices" in a:
        i = a.index("--voices")
        voices = {int(g): l for g, l in (x.split(":") for x in a[i + 1].split(","))}
        del a[i:i + 2]
    steps_f, patch_f, v420, ref, dut = a
    frames = [f for f in mbsyx.frames_from_syx(open(patch_f, "rb").read()) if f[:2] != (0x01, 0x20)]

    def patch(hold):
        fr = list(frames) + ([(0x01, 0x20, 0x00, round(hold * 10))] if hold is not None else [])
        return list(mbsyx.to_syx(fr))

    steps = json.load(open(steps_f))
    fa = next(i for i, s in enumerate(steps) if 0xFA in s["bytes"])
    steps = steps[fa:]
    t0 = steps[0]["ms"]
    start = 1500 * MS
    ev = [("-p", 20 * MS, None)] + [("b", start + int((s["ms"] - t0) * MS), s["bytes"]) for s in steps]
    end = ev[-1][1] + 100 * MS
    RUN["st"] = 0
    play = [(start + int((s["ms"] - t0) * MS), s["bytes"]) for s in steps if note_ons(s["bytes"])]
    allsteps = [start + int((s["ms"] - t0) * MS) for s in steps]

    def run(fw, hold):
        ev[0] = ("-p", 20 * MS, patch(hold))
        return mbsim.simulate(fw, ev, end)

    res = {}
    runs = [("v4.20", v420, None), ("fixed ref", ref, None), ("MB-ALIGN hold off", dut, 0)] + \
        [(f"MB-ALIGN hold {h}", dut, h) for h in holds]
    for name, fw, hold in runs:
        res[name] = run(fw, hold)

    for name in ["v4.20", "MB-ALIGN hold off"] + [f"MB-ALIGN hold {h}" for h in holds]:
        loads, dac = res[name]
        print(f"\n{name}   (ms after the step's first byte; * = pitch not final at gate open)")
        kinds, offs, late_cv = {}, [], 0
        for c, bs in play:
            r = rises(loads, c, c + 15 * MS)
            row = {}
            for g, x in r.items():
                bad = g in voices and cv_at(dac, x)[DAC[voices[g]]] != cv_at(dac, x + 3 * MS)[DAC[voices[g]]]
                late_cv += bad
                row[g] = ((x - c) / MS, bad)
                offs.append((x - c) / MS)
            kinds.setdefault(" ".join(f"{b:02X}" for b in bs), []).append(row)
        for key, reps in kinds.items():
            gates = sorted({g for r in reps for g in r})
            cells = []
            for g in gates:
                v = [r[g][0] for r in reps if g in r]
                star = "*" if any(r[g][1] for r in reps if g in r) else ""
                lab = f"g{g}" + (f"/CV{voices[g]}" if g in voices else "")
                cells.append(f"{lab} {statistics.mean(v):.2f}{star}")
            print(f"  {key:40s} x{len(reps):2d}  " + "  ".join(cells))
        ontime = sum(1 for v in offs if v <= min(offs) + 0.1)
        print(f"  ALL: {min(offs):.2f} .. {max(offs):.2f} ms  (wobble {max(offs) - min(offs):.2f} ms), "
              f"mean {statistics.mean(offs):.2f} ms, on time {ontime}/{len(offs)} gate hits, "
              f"gates opened before their pitch was final: {late_cv}")

    print("\nfunction vs fixed reference (v4.20 + stuck-gate fix)")
    r_loads, r_dac = res["fixed ref"]
    r_e = edges(r_loads)
    bounds = allsteps + [end]
    ok_all = True
    for name in ["MB-ALIGN hold off"] + [f"MB-ALIGN hold {h}" for h in holds]:
        d_loads, d_dac = res[name]
        d_e = edges(d_loads)
        bad_g = [g for g in r_e if [l for _, l in r_e[g]] != [l for _, l in d_e[g]]]
        bad_cv = [round(bounds[i] / MS) for i in range(len(allsteps))
                  if bounds[i + 1] - bounds[i] > 8 * MS
                  and cv_at(r_dac, bounds[i + 1] - 1 * MS) != cv_at(d_dac, bounds[i + 1] - 1 * MS)]
        stuck = [g for g in d_e if d_e[g] and d_e[g][-1][1] == 1]
        ok = not bad_g and not bad_cv and not stuck
        ok_all &= ok
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: same gate on/off sequence on all 12 gates "
              f"({sum(len(v) for v in r_e.values())} edges){'' if not bad_g else f', differ {bad_g}'}; "
              f"same settled CV on {len(allsteps)} steps{'' if not bad_cv else f', differ at {bad_cv[:4]} ms'}; "
              f"stuck at end: {stuck or 'none'}")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
