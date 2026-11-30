#!/usr/bin/env python3
"""
fwtest.py - hard simulator tests for the MB-ALIGN firmware.

Runs the firmware under test (DUT) and the reference firmware (your Mutant
Brain v4.20 = CV.OCD 5.0) in gpsim with identical MIDI, and checks:

  T1 timing   every step type x hold setting: gates never early, all gates of a
              step fire together, no wobble between step types
  T2 function same gate edges and same pitch-CV values as the reference
              (hold 0 and hold on), trigger lengths kept
  T3 stress   7 notes per step at 300 BPM + CC stream + clock: nothing lost/stuck
  T4 wrap     long and odd gaps (timer wrap at 262 ms) keep alignment
  T5 live     hold changed by NRPN CCs while running

usage: fwtest.py --ref mb420.hex --dut out/mb_align.hex [--holds 2.5 3.4 4.5]
"""
import argparse
import os
import random
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools", "sim"))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import mbsim   # noqa: E402
import mbsyx   # noqa: E402

MS = 4000  # cycles per ms
BITS = mbsim.GATE_BITS
CFG = {
    "global": {"channel": 10, "trigger_ms": 10},
    "inputs": {str(i): {"channel": i, "note_min": 0, "note_max": 127, "velocity_min": 1,
                        "bend_range": 2, "priority": "last"} for i in (1, 2, 3)},
    "cv": {"A": {"source": "input1", "output": "note1"}, "B": {"source": "input2", "output": "note1"},
           "C": {"source": "input3", "output": "note1"},
           "D": {"source": "cc", "cc": 1, "channel": 1, "volts": 5}},
    "gates": {"1": {"source": "input1", "event": "note1", "trigger": "gate"},
              "2": {"source": "input2", "event": "note1", "trigger": "gate"},
              "3": {"source": "input3", "event": "note1", "trigger": "gate"},
              "4": {"source": "clock", "ticks": 1, "trigger": 5},
              "5": {"source": "note", "note": 36, "channel": 10, "trigger": 10},
              "6": {"source": "note", "note": 38, "channel": 10, "trigger": 10},
              "7": {"source": "note", "note": 42, "channel": 10, "trigger": 10},
              "8": {"source": "note", "note": 46, "channel": 10, "trigger": 10}},
}
K, SN, HH, OH = [0x99, 36, 100], [0x99, 38, 100], [0x99, 42, 100], [0x99, 46, 100]
V = [[0x90, 60, 100], [0x91, 64, 100], [0x92, 67, 100]]
STEPS = {
    "hat": [HH], "kick+hat": [K, HH], "kick+snare+hat": [K, SN, HH],
    "voice+hat": [V[0], HH], "kick+voice+hat+voice": [K, V[0], HH, V[1]],
    "hat+kick+voice+voice": [HH, K, V[0], V[1]], "4 drums": [K, SN, HH, OH],
    "3 voices": V, "voice+3 drums": [V[0], K, SN, HH],
}
results = []


def check(name, ok, detail):
    results.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}", flush=True)


def patch(hold):
    cfg = dict(CFG)
    cfg["global"] = dict(CFG["global"])
    if hold is not None:
        cfg["global"]["align_hold_ms"] = hold
    return list(mbsyx.to_syx(mbsyx.build_frames(cfg)))


COST = {"clock": 0.25, "drum": 0.45, "voice": 0.85, "other": 0.4}  # ms of processing per message


def fits(msgs, hold):
    """would every message of this step be processed before step + hold?"""
    t, busy, cv_ready = 0.32, 0.32 + COST["clock"], 0.0   # F8 first
    for m in msgs:
        t += 0.32 * len(m)
        kind = "drum" if m[0] == 0x99 else "voice" if m[0] & 0xF0 in (0x80, 0x90) else "other"
        busy = max(busy, t) + COST[kind]
        if kind == "voice":
            cv_ready = busy                 # its pitch must reach the DAC before the gate
    return busy + 0.1 <= hold and cv_ready + 0.6 <= hold


def offs_for(msgs):
    return [b for m in msgs if m[0] & 0xF0 == 0x90 for b in (0x80 | (m[0] & 15), m[1], 0)]


def rises(loads, t0, t1):
    """first rise of each gate in [t0, t1) -> {gate: cycle}"""
    prev = 0
    for c, w in loads:
        if c >= t0:
            break
        prev = w
    out = {}
    for c, w in loads:
        if c < t0:
            continue
        if c >= t1:
            break
        for g, b in enumerate(BITS):
            if g + 1 not in out and (w & b) and not (prev & b):
                out[g + 1] = c
        prev = w
    return out


def edges(loads):
    """per gate list of (cycle, level) edges"""
    e, prev = {g + 1: [] for g in range(12)}, 0
    for c, w in loads:
        for g, b in enumerate(BITS):
            if (w & b) != (prev & b):
                e[g + 1].append((c, 1 if w & b else 0))
        prev = w
    return e


def t1_timing(dut, hold, reps=12):
    ev = [("-p", 20 * MS, patch(hold)), ("-s", 1500 * MS, [0xFA])]
    t, rnd, marks = 1600 * MS, random.Random(7), []
    for r in range(reps):
        for name, msgs in STEPS.items():
            t += 125 * MS + rnd.randrange(0, 2 * MS)
            ev.append(("step", t, [0xF8] + [b for m in msgs for b in m]))
            ev.append(("-off", t + 60 * MS, offs_for(msgs)))
            marks.append((name, t))
    loads, _ = mbsim.simulate(dut, ev, t + 200 * MS)
    per = {}
    for name, t0 in marks:
        r = rises(loads, t0, t0 + 40 * MS)
        per.setdefault(name, []).append({g: (c - t0) / MS for g, c in r.items()})
    return per


def run_t1(dut, holds):
    print("T1 timing (ms from the step's first MIDI byte)")
    for hold in holds:
        per = t1_timing(dut, hold)
        early, spread_bad, lines = [], [], []
        allt = {}
        for name, reps in per.items():
            gates = sorted({g for rep in reps for g in rep})
            mean = {g: statistics.mean(rep[g] for rep in reps if g in rep) for g in gates}
            ok_fit = hold and fits(STEPS[name], hold)
            sp = max(mean.values()) - min(mean.values()) if mean else 0
            lines.append(f"    {name:22s} " + " ".join(f"g{g}={mean[g]:.2f}" for g in gates) + f"  spread {sp:.2f}")
            for rep in reps:
                for g, v in rep.items():
                    allt.setdefault(g, []).append(v)
                    if hold and v < hold - 0.06:
                        early.append((name, g, v))
            if ok_fit and sp > 0.15:
                spread_bad.append((name, round(sp, 2)))
        print(f"  hold {hold} ms:")
        print("\n".join(lines))
        if hold:
            check(f"T1 hold {hold}: never early", not early, f"{len(early)} early gates" + (f" e.g. {early[:3]}" if early else ""))
            check(f"T1 hold {hold}: steps that fit fire together (<=0.15 ms)", not spread_bad, str(spread_bad) if spread_bad else "all aligned")
            wob = {g: max(v) - min(v) for g, v in allt.items()}
            fit_names = [n for n in STEPS if fits(STEPS[n], hold)]
            fit_wob = {}
            for n in fit_names:
                for rep in per[n]:
                    for g, v in rep.items():
                        fit_wob.setdefault(g, []).append(v)
            fw = max((max(v) - min(v) for v in fit_wob.values()), default=0)
            check(f"T1 hold {hold}: wobble across fitting step types <=0.15 ms", fw <= 0.15, f"{fw:.3f} ms (all steps incl. overfull: {max(wob.values()):.2f} ms)")


def music(seconds=4.0, bpm=120, seed=3, dense=False):
    """random but realistic stream: clock, drums, 3 voices, CC1, bends in their own bursts"""
    rnd = random.Random(seed)
    ev, t = [("-s", 1500 * MS, [0xFA])], 1500 * MS
    tick = 60000.0 / bpm / 24
    n_ticks = int(seconds * 1000 / tick)
    held = {}
    for k in range(n_ticks):
        tt = t + int((k + 1) * tick * MS)
        step = [0xF8]
        if k % 6 == 0:
            for ch, note in list(held.items()):
                if rnd.random() < 0.6 or dense:
                    step += [0x80 | ch, note, 0]
                    del held[ch]
            for d in (36, 38, 42, 46):
                if dense or rnd.random() < 0.35:
                    step += [0x99, d, rnd.randrange(1, 128)]
            for ch in (0, 1, 2):
                if ch not in held and (dense or rnd.random() < 0.4):
                    note = rnd.randrange(36, 85)
                    step += [0x90 | ch, note, 100]
                    held[ch] = note
        ev.append(("step", tt, step))
        if k % 6 == 3:
            ev.append(("cc", tt + 6 * MS, [0xB0, 1, rnd.randrange(128)]))
        if k % 12 == 9:
            ev.append(("bend", tt + 9 * MS, [0xE0, 0, rnd.randrange(32, 96)]))
        if dense:
            for j in range(1, 4):
                ev.append(("cc", tt + j * int(tick * MS / 4), [0xB0, 1, rnd.randrange(128)]))
    end = t + int((n_ticks + 30) * tick * MS)
    offs = [b for ch, note in held.items() for b in (0x80 | ch, note, 0)]
    ev.append(("-alloff", end - 20 * MS, offs or [0xFE]))
    return ev, end


def run_t2(ref, dut, holds):
    print("T2 function vs reference")
    ev, end = music()
    r_loads, r_dac = mbsim.simulate(ref, [("-p", 20 * MS, patch(None))] + ev, end)
    r_e = edges(r_loads)
    r_cv = dedupe([v for _, v in r_dac])
    r_len = trig_lens(r_e)
    steps_t = [c for l, c, d in ev if l == "step"]
    r_settled = [cv_at(r_dac, t - 1 * MS) for t in steps_t] + [cv_at(r_dac, end)]
    print(f"  reference 10 ms triggers: {min(r_len):.2f}..{max(r_len):.2f} ms")
    for hold in [0] + list(holds):
        d_loads, d_dac = mbsim.simulate(dut, [("-p", 20 * MS, patch(hold))] + ev, end)
        d_e = edges(d_loads)
        bad = [g for g in r_e if [l for _, l in r_e[g]] != [l for _, l in d_e[g]]]
        check(f"T2 hold {hold}: same gate edges on all 12 gates", not bad,
              f"{sum(len(v) for v in r_e.values())} edges" + (f", differ on gates {bad}" if bad else ""))
        d_cv = dedupe([v for _, v in d_dac])
        if hold == 0:
            check(f"T2 hold {hold}: same CV values sequence", d_cv == r_cv,
                  f"{len(r_cv)} distinct CV states" + ("" if d_cv == r_cv else f" vs {len(d_cv)}; first diff at {first_diff(r_cv, d_cv)}"))
        else:  # held: one DAC write per step, so compare the settled value before every step
            d_settled = [cv_at(d_dac, t - 1 * MS) for t in steps_t] + [cv_at(d_dac, end)]
            check(f"T2 hold {hold}: same settled CV at every step", d_settled == r_settled,
                  f"{len(steps_t)} steps" + ("" if d_settled == r_settled else f"; first diff {first_diff(r_settled, d_settled)}"))
        late = cv_late(d_e, d_dac)
        check(f"T2 hold {hold}: voice gates never open before their pitch is on the DAC", not late,
              f"{sum(1 for g in (1, 2, 3) for _, l in d_e[g] if l)} voice gate opens" + (f", {len(late)} early e.g. {late[:2]}" if late else ""))
        lens = trig_lens(d_e)
        lim = max(12.0, max(r_len) + 0.5)
        check(f"T2 hold {hold}: 10 ms triggers 9..{lim:.1f} ms (not worse than reference)",
              bool(lens) and min(lens) >= 9 and max(lens) <= lim,
              f"min {min(lens):.2f} max {max(lens):.2f} ms over {len(lens)} triggers")


CV_CH = {1: 3, 2: 0, 3: 2}  # voice gate -> DAC channel (CV A->D, B->A, C->C)


def cv_at(dac, t):
    v = [0, 0, 0, 0]
    for c, val in dac:
        if c > t:
            break
        v = val
    return v


def cv_late(e, dac):
    """gate rises where the DAC still showed another value than 3 ms later"""
    bad = []
    for g, ch in CV_CH.items():
        for c, l in e[g]:
            if l and cv_at(dac, c)[ch] != cv_at(dac, c + 3 * MS)[ch]:
                bad.append((g, round(c / MS, 2)))
    return bad


def trig_lens(e):
    out = []
    for g in (5, 6, 7, 8):
        for (c1, l1), (c2, l2) in zip(e[g], e[g][1:]):
            if l1 == 1 and l2 == 0:
                out.append((c2 - c1) / MS)
    return out


def dedupe(seq):
    out = []
    for v in seq:
        if not out or out[-1] != v:
            out.append(v)
    return out


def first_diff(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return f"#{i}: ref {x} dut {y}"
    return f"length {len(a)} vs {len(b)}"


def run_t3(ref, dut, hold, bpm):
    print(f"T3 stress: 4 drums + 3 voices on EVERY 16th at {bpm} BPM + CC stream")
    ev, end = music(seconds=4.0, bpm=bpm, seed=5, dense=True)
    steps = sum(1 for x in ev if x[0] == "step" and len(x[2]) > 1)
    for name, fw, h in (("ref", ref, None), ("dut", dut, hold)):
        loads, dac = mbsim.simulate(fw, [("-p", 20 * MS, patch(h))] + ev, end)
        e = edges(loads)
        drum_rises = [sum(1 for _, l in e[g] if l) for g in (5, 6, 7, 8)]
        stuck = [g for g in range(1, 13) if g != 4 and e[g] and e[g][-1][1] == 1]
        if name == "ref":
            print(f"  reference v4.20: drum triggers {drum_rises} of {steps}, stuck gates {stuck or 'none'}")
            continue
        check(f"T3 {bpm} BPM hold {hold}: no lost drum triggers", drum_rises == [steps] * 4, f"{drum_rises} of {steps}")
        check(f"T3 {bpm} BPM hold {hold}: no stuck gates at the end", not stuck, f"stuck {stuck}" if stuck else "all off")


def run_t4(dut, hold):
    print("T4 time-base wrap (gaps of 140, 270, 300, 1000 ms)")
    ev, t, marks = [("-p", 20 * MS, patch(hold)), ("-s", 1500 * MS, [0xFA])], 1600 * MS, []
    for gap in (140, 270, 300, 1000, 131, 262, 263, 50):
        t += gap * MS
        msgs = [K, HH] if hold >= 2.9 else [HH]  # a step that fits the hold
        ev.append(("step", t, [0xF8] + [b for m in msgs for b in m]))
        ev.append(("-off", t + 30 * MS, offs_for(msgs)))
        marks.append(t)
    loads, _ = mbsim.simulate(dut, ev, t + 100 * MS)
    times = [((c - t0) / MS) for t0 in marks for c in rises(loads, t0, t0 + 40 * MS).values()]
    ok = times and all(abs(x - hold) <= 0.1 for x in times)
    check(f"T4 hold {hold}: aligned after every gap", ok, f"{len(times)} gates, {min(times):.2f}..{max(times):.2f} ms" if times else "no gates")


def run_t5(dut):
    print("T5 live NRPN hold change (off -> 3.4 ms -> off)")
    nrpn = lambda v: [0xB0, 99, 1, 0xB0, 98, 0x20, 0xB0, 6, 0, 0xB0, 38, v]  # noqa: E731
    ev, t, marks = [("-p", 20 * MS, patch(None)), ("-s", 1500 * MS, [0xFA])], 1600 * MS, []
    for phase, v in (("off", None), ("3.4", 34), ("off2", 0)):
        if v is not None:
            t += 50 * MS
            ev.append(("nrpn", t, nrpn(v)))
        for _ in range(5):
            t += 125 * MS
            ev.append(("step", t, [0xF8] + HH))
            ev.append(("-off", t + 30 * MS, offs_for([HH])))
            marks.append((phase, t))
    loads, _ = mbsim.simulate(dut, ev, t + 100 * MS)
    by = {}
    for phase, t0 in marks:
        r = rises(loads, t0, t0 + 40 * MS)
        if 7 in r:
            by.setdefault(phase, []).append((r[7] - t0) / MS)
    m = {k: statistics.mean(v) for k, v in by.items()}
    ok = len(m) == 3 and abs(m["3.4"] - 3.4) <= 0.1 and m["off"] < 3.0 and m["off2"] < 3.0
    check("T5 NRPN switches hold live", ok, " ".join(f"{k}={v:.2f}ms" for k, v in m.items()))


# ---------------------------------------------------------------- T6/T7/T8
CFG_ALL = {
    "global": {"channel": 10, "trigger_ms": 7},
    "inputs": {"1": {"channel": 1, "note_min": 24, "note_max": 108, "velocity_min": 1, "bend_range": 12, "priority": "highest"},
               "2": {"channel": 2, "note_min": 0, "note_max": 127, "velocity_min": 20, "bend_range": 2, "priority": "lowest"},
               "3": {"channel": 3, "note_min": 0, "note_max": 127, "velocity_min": 1, "bend_range": 2, "priority": "cycle3"},
               "4": {"channel": 4, "note_min": 0, "note_max": 127, "velocity_min": 1, "bend_range": 2, "priority": "chord3"}},
    "cv": {"A": {"source": "input1", "output": "note1", "scheme": "hz/v", "transpose": -12},
           "B": {"source": "input2", "output": "velocity", "volts": 8},
           "C": {"source": "input3", "output": "note1", "scheme": "1.2v/oct", "transpose": 7, "cal_scale": 70, "cal_offset": 60},
           "D": {"source": "input4", "output": "note2"}},
    "gates": {"1": {"source": "input1", "event": "note1", "trigger": "gate"},
              "2": {"source": "input2", "event": "any_note", "trigger": "retrig"},
              "3": {"source": "input3", "event": "note1", "trigger": 15},
              "4": {"source": "input4", "event": "all_notes_off", "trigger": "gate"},
              "5": {"source": "note", "note": 36, "note_max": 39, "channel": 10, "velocity_min": 30, "trigger": "global"},
              "6": {"source": "note", "note": 42, "channel": "omni", "trigger": "retrig"},
              "7": {"source": "cc_above", "cc": 1, "channel": 1, "threshold": 64, "trigger": "gate"},
              "8": {"source": "cc_below", "cc": 74, "channel": 2, "threshold": 40, "trigger": 3},
              "9": {"source": "clock", "ticks": 3, "tick_offset": 1, "trigger": 2},
              "10": {"source": "clock_running", "ticks": 12, "trigger": "global"},
              "11": {"source": "running", "trigger": "gate"},
              "12": {"source": "start_stop", "trigger": 5}},
}


def patch_all(hold):
    cfg = dict(CFG_ALL)
    cfg["global"] = dict(CFG_ALL["global"])
    if hold is not None:
        cfg["global"]["align_hold_ms"] = hold
    return list(mbsyx.to_syx(mbsyx.build_frames(cfg)))


def music_all(seconds=5.0, bpm=128, seed=1, rs=False, interleave=False, sparse=False):
    """every feature: 4 inputs (chords/cycles), drums incl. velocity limits, CCs,
    bends, start/stop/continue, optional running status and F8 inside messages"""
    rnd = random.Random(seed)
    ev, t = [("-s", 1500 * MS, [0xFA])], 1500 * MS
    tick = 60000.0 / bpm / 24
    held = {0: [], 1: [], 2: [], 3: []}
    n = int(seconds * 1000 / tick)
    last_status = None
    for k in range(n):
        tt = t + int((k + 1) * tick * MS)
        step = [0xF8]
        if k % 6 == 0:
            msgs = []
            for ch in range(4):
                acted = False
                for note in list(held[ch]):
                    if rnd.random() < 0.5 and not (sparse and acted):
                        msgs.append([0x80 | ch, note, 0] if rnd.random() < 0.5 else [0x90 | ch, note, 0])
                        held[ch].remove(note)
                        acted = True
                if rnd.random() < 0.45 and len(held[ch]) < 4 and not (sparse and acted):
                    note = rnd.randrange(30, 100)
                    if sparse and note == 42:   # omni gate 6 would get two events in one step
                        note = 43
                    if note not in held[ch]:
                        msgs.append([0x90 | ch, note, rnd.randrange(1, 128)])
                        held[ch].append(note)
            drums = (36, 37, 38, 42)
            if sparse:
                drums = (rnd.choice((36, 37, 38)), 42)
            for d in drums:
                if rnd.random() < 0.3:
                    msgs.append([0x99, d, rnd.randrange(1, 128)])
            rnd.shuffle(msgs)
            for m in msgs:
                if rs and m[0] == last_status:
                    step += m[1:]
                else:
                    step += m
                last_status = m[0]
            if interleave and len(step) > 4:
                pos = rnd.randrange(2, len(step))
                step = step[:pos] + [0xF8] + step[pos:]   # realtime byte inside a message
        ev.append(("step", tt, step))
        last_status = None
        if k % 6 == 3:
            ev.append(("cc", tt + 5 * MS, [0xB0, 1, rnd.randrange(128), 0xB1, 74, rnd.randrange(128)]))
        if k % 12 == 7:
            ev.append(("bend", tt + 8 * MS, [0xE0 | rnd.randrange(4), rnd.randrange(128), rnd.randrange(128)]))
        if k == n // 2:
            ev.append(("stop", tt + 3 * MS, [0xFC]))
            ev.append(("cont", tt + 11 * MS, [0xFB]))
        if interleave and k % 4 == 1:
            ev.append(("fe", tt + 2 * MS, [0xFE]))
    end = t + int((n + 40) * tick * MS)
    offs = [b for ch, notes in held.items() for note in notes for b in (0x80 | ch, note, 0)]
    ev.append(("-alloff", end - 25 * MS, offs or [0xFE]))
    return ev, end


def compare(ref, dut, patch_fn, ev, end, holds, tag):
    r_loads, r_dac = mbsim.simulate(ref, [("-p", 20 * MS, patch_fn(None))] + ev, end)
    r_e = edges(r_loads)
    r_cv = dedupe([v for _, v in r_dac])
    steps_t = [c for l, c, d in ev if l == "step"]
    r_set = [cv_at(r_dac, x - 1 * MS) for x in steps_t] + [cv_at(r_dac, end)]
    for hold in holds:
        d_loads, d_dac = mbsim.simulate(dut, [("-p", 20 * MS, patch_fn(hold))] + ev, end)
        d_e = edges(d_loads)
        bad = [g for g in r_e if [l for _, l in r_e[g]] != [l for _, l in d_e[g]]]
        check(f"{tag} hold {hold}: same gate edges", not bad,
              f"{sum(len(v) for v in r_e.values())} edges" + (f", differ on gates {bad}" if bad else ""))
        if hold == 0:
            d_cv = dedupe([v for _, v in d_dac])
            check(f"{tag} hold {hold}: same CV sequence", d_cv == r_cv,
                  f"{len(r_cv)} states" + ("" if d_cv == r_cv else f"; {first_diff(r_cv, d_cv)}"))
        else:
            d_set = [cv_at(d_dac, x - 1 * MS) for x in steps_t] + [cv_at(d_dac, end)]
            check(f"{tag} hold {hold}: same settled CV", d_set == r_set,
                  f"{len(steps_t)} steps" + ("" if d_set == r_set else f"; {first_diff(r_set, d_set)}"))


def run_t6(ref, dut, holds, seeds):
    print("T6 feature matrix, tier 1 (strict vs reference; <=1 message per input per step)")
    for sd in seeds:
        ev, end = music_all(seed=sd, sparse=True)
        compare(ref, dut, patch_all, ev, end, [0] + list(holds), f"T6 seed {sd}")
    print("T6 feature matrix, tier 2 (dense steps: hold on vs hold off, settled states + fired triggers)")
    for sd in seeds:
        ev, end = music_all(seed=sd + 100)
        steps = [c for l, c, d in ev if l == "step"]
        base = mbsim.simulate(dut, [("-p", 20 * MS, patch_all(0))] + ev, end)
        for hold in holds:
            cur = mbsim.simulate(dut, [("-p", 20 * MS, patch_all(hold))] + ev, end)
            diff = settled_diff(base, cur, steps, end)
            check(f"T6b seed {sd + 100} hold {hold}: same settled gates/CVs and fired triggers per step", not diff,
                  f"{len(steps)} steps" + (f"; {len(diff)} differ, e.g. {diff[:2]}" if diff else ""))


def gate_level(loads, t):
    w = 0
    for c, v in loads:
        if c > t:
            break
        w = v
    return w


def settled_diff(a, b, steps, end):
    (la, da), (lb, db) = a, b
    out = []
    bounds = steps + [end]
    trig_gates = (3, 5, 6, 8, 9, 10, 12)      # gates with a trigger length: compare 'fired in step'
    for i, t0 in enumerate(steps):
        t1 = bounds[i + 1]
        if t1 - t0 < 8 * MS:
            continue
        held_bits = BITS[0] | BITS[1] | BITS[3] | BITS[6] | BITS[10]   # gate-mode gates 1, 2, 4, 7, 11
        sa, sb = gate_level(la, t1 - 1 * MS) & held_bits, gate_level(lb, t1 - 1 * MS) & held_bits
        if sa != sb:
            out.append((round(t0 / MS, 1), "gates", hex(sa), hex(sb)))
        if cv_at(da, t1 - 1 * MS) != cv_at(db, t1 - 1 * MS):
            out.append((round(t0 / MS, 1), "cv"))
        ra, rb = rises(la, t0, t1), rises(lb, t0, t1)
        fa = {g for g in ra if g in trig_gates}
        fb = {g for g in rb if g in trig_gates}
        if fa != fb:
            out.append((round(t0 / MS, 1), "fired", sorted(fa), sorted(fb)))
    return out


def run_t7(ref, dut, holds):
    print("T7 robustness: running status, F8 inside messages, active sensing")
    ev, end = music_all(seed=11, rs=True, interleave=True, sparse=True)
    compare(ref, dut, patch_all, ev, end, holds, "T7")
    print("T7b patch reload while playing (module freezes ~1 s; bytes during the freeze may be dropped)")
    ev, end = music_all(seed=12, seconds=6.0)
    steps = [c for l, c, d in ev if l == "step"]
    reload_t = steps[len(steps) // 3]
    ev = ev + [("-reload", reload_t + 2 * MS, patch_all(None))]
    for hold in holds:
        d_loads, _ = mbsim.simulate(dut, [("-p", 20 * MS, patch_all(hold))] + ev, end)
        e = edges(d_loads)
        after = sum(1 for g in (5, 6) for c, l in e[g] if l and c > reload_t + 1600 * MS)
        check(f"T7b hold {hold}: drums play again after the reload", after > 3, f"{after} drum hits after the freeze")
        r_e = edges(mbsim.simulate(ref, [("-p", 20 * MS, patch_all(None))] + ev, end)[0])
        st_d = [g for g in (1, 2, 3, 5, 6, 7, 8) if e[g] and e[g][-1][1] == 1]
        st_r = [g for g in (1, 2, 3, 5, 6, 7, 8) if r_e[g] and r_e[g][-1][1] == 1]
        check(f"T7b hold {hold}: no more stuck gates than the reference", set(st_d) <= set(st_r),
              f"dut {st_d or 'none'}, reference {st_r or 'none'} (notes lost in the freeze)")


def run_t9(ref_orig, dut):
    print("T9 stuck-gate bug of v4.20 (note-off while its CV is still being written)")
    ev, t = [("-p", 20 * MS, patch_all(None)), ("-s", 1500 * MS, [0xFA])], 1600 * MS
    rnd = random.Random(9)
    for k in range(60):     # two notes held, both released in one burst, repeatedly
        t += 60 * MS
        a, b = rnd.randrange(40, 60), rnd.randrange(61, 90)
        ev.append(("on", t, [0x90, a, 100, 0x90, b, 100]))
        ev.append(("off", t + 30 * MS, [0x90, b, 0, 0x90, a, 0]))
    end = t + 100 * MS
    res = {}
    for name, fw in (("v4.20", ref_orig), ("new", dut)):
        loads, _ = mbsim.simulate(fw, ev, end)
        e = edges(loads)[1]
        # gate 1 must be low 20 ms after every release burst
        res[name] = sum(1 for _, c, d in ev[2:] if d[2] == 0 and any(True for cc, l in [max([x for x in e if x[0] <= c + 20 * MS], default=(0, 0))] if l == 1))
    print(f"  gate stuck high after release: v4.20 {res['v4.20']} of 60, new firmware {res['new']} of 60")
    check("T9 new firmware: no stuck gates", res["new"] == 0, f"{res['new']} stuck (v4.20: {res['v4.20']})")


def run_t8(ref, dut, hold):
    print("T8 long run: 60 s of music (time base wraps ~460 times)")
    ev, end = music(seconds=60.0, bpm=126, seed=21)
    r_loads, _ = mbsim.simulate(ref, [("-p", 20 * MS, patch(None))] + ev, end)
    d_loads, d_dac = mbsim.simulate(dut, [("-p", 20 * MS, patch(hold))] + ev, end)
    r_e, d_e = edges(r_loads), edges(d_loads)
    bad = [g for g in r_e if [l for _, l in r_e[g]] != [l for _, l in d_e[g]]]
    check(f"T8 hold {hold}: 60 s same gate edges", not bad, f"{sum(len(v) for v in r_e.values())} edges" + (f", differ {bad}" if bad else ""))
    # alignment over the whole minute: drum/clock rises relative to their step
    def parse(d):
        msgs, i = [], 1
        while i + 2 < len(d) + 1 and i < len(d):
            msgs.append(d[i:i + 3])
            i += 3
        return msgs
    steps = [c for l, c, d in ev if l == "step" and len(d) > 1 and fits(parse(d), hold)]
    offs = []
    for t0 in steps:
        r = rises(d_loads, t0, t0 + 20 * MS)
        offs += [(c - t0) / MS for g, c in r.items() if g in (4, 5, 6, 7, 8)]
    ok = offs and max(offs) - min(offs) <= 0.2 if hold else True
    check(f"T8 hold {hold}: drum/clock offsets over 60 s", ok, f"{len(offs)} gates, {min(offs):.3f}..{max(offs):.3f} ms")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--dut", required=True)
    ap.add_argument("--ref2", help="reference for T6-T8 (v4.20 port + stuck-gate fix); default --ref")
    ap.add_argument("--holds", type=float, nargs="+", default=[2.5, 3.4, 4.5])
    ap.add_argument("--only", help="comma list of tests, e.g. T1,T4")
    a = ap.parse_args()
    ref, dut = os.path.abspath(a.ref), os.path.abspath(a.dut)
    only = set((a.only or "T1,T2,T3,T4,T5,T6,T7,T8,T9").split(","))
    ref2 = os.path.abspath(a.ref2) if a.ref2 else ref
    if "T1" in only:
        run_t1(dut, [0] + a.holds)
    if "T2" in only:
        run_t2(ref, dut, a.holds)
    for h in a.holds:
        if "T3" in only:
            run_t3(ref, dut, h, 120)
            run_t3(ref, dut, h, 200)
        if "T4" in only:
            run_t4(dut, h)
    if "T5" in only:
        run_t5(dut)
    if "T6" in only:
        run_t6(ref2, dut, a.holds, [1, 2, 3])
    if "T7" in only:
        run_t7(ref2, dut, [0] + a.holds)
    if "T8" in only:
        run_t8(ref2, dut, 3.4)
    if "T9" in only:
        run_t9(ref, dut)
    fails = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(fails)}/{len(results)} checks passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
