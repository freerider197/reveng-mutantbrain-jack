#!/usr/bin/env python3
"""
mbsim.py - run the real CV.OCD / Mutant Brain firmware in the gpsim PIC
simulator and measure, to the instruction cycle, how long it takes from a
MIDI byte arriving on the DIN input to a gate output actually changing.

Requires: gpsim (apt install gpsim), a firmware .hex for PIC16F1825
(e.g. vendor/cvocd.a/firmware/Release/Current/cvocd_rev5.3.A6.hex).

Timing model:
  Fosc 16 MHz -> 4 MHz instruction clock -> 1 cycle = 0.25 us
  MIDI 31250 baud -> 1 bit = 32 us = 128 cycles, 1 byte (10 bits) = 320 us

Gate outputs are driven by two 8-bit shift registers loaded by bit-banging
RA0/RA1 (data), RA4 (clock) and RA5 (latch). A gate changes when RA5 rises,
so that edge is what we time.

Usage:
  mbsim.py --hex FW.hex                       # built-in test patch
  mbsim.py --hex FW.hex --patch my.syx --note 36 --channel 10   # YOUR patch
  mbsim.py --hex FW.hex --jitter 200          # 200 random-phase notes
  mbsim.py --hex FW.hex --keep out/           # keep gpsim script + log
"""
import argparse
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile

CYC_PER_US = 4
BIT = 128  # cycles per MIDI bit
WINDOW = 10 * 1000 * CYC_PER_US  # a gate change later than 10 ms is not caused by the event

# shift-register bit for each gate (gate.c SRB_*), gate index 0..11
GATE_BITS = [0x0004, 0x0008, 0x0002, 0x0001, 0x0100, 0x0200,
             0x0400, 0x0800, 0x1000, 0x2000, 0x4000, 0x8000]

SYSEX_HDR = [0xF0, 0x00, 0x7F, 0x15]


def us(c):
    return c / CYC_PER_US


def uart_edges(t0, data):
    """(cycle, level) edges for bytes sent back-to-back from cycle t0.
    Returns edges and list of (byte, start_cycle, stop_end_cycle)."""
    edges, frames, t = [], [], t0
    for b in data:
        bits = [0] + [(b >> i) & 1 for i in range(8)] + [1]
        for i, lvl in enumerate(bits):
            edges.append((t + i * BIT, lvl))
        frames.append((b, t, t + 10 * BIT))
        t += 10 * BIT
    return edges, frames, t


def default_patch():
    """Test configuration (same 4-byte param format as the editor).
    gate1: clock 1/16, gate2: raw MIDI note 36 omni, gate3: input1 note gate,
    gate4: clock 24ppqn, CV1: input1 pitch."""
    p = [
        (0x01, 0x02, 0x00, 0x01), (0x01, 0x0C, 0x01, 0x0F),           # global ch1, 15ms
        (0x0B, 0x01, 0x01, 0x00), (0x0B, 0x02, 0x01, 0x00),           # input1 on, omni
        (0x0B, 0x03, 0x00, 0x00), (0x0B, 0x04, 0x00, 0x7F),
        (0x0B, 0x05, 0x00, 0x01), (0x0B, 0x07, 0x00, 0x03), (0x0B, 0x08, 0x00, 0x00),
        (0x15, 0x01, 0x0B, 0x01), (0x15, 0x10, 0x00, 0x00), (0x15, 0x0E, 0x00, 0x40),
        (0x1F, 0x01, 0x14, 0x06), (0x1F, 0x0B, 0x00, 0x00), (0x1F, 0x0C, 0x02, 0x00),
        (0x20, 0x01, 0x01, 0x24), (0x20, 0x02, 0x01, 0x00), (0x20, 0x04, 0x00, 0x00),
        (0x20, 0x05, 0x00, 0x01), (0x20, 0x0C, 0x02, 0x00),
        (0x21, 0x01, 0x0B, 0x01), (0x21, 0x0C, 0x00, 0x00),
        (0x22, 0x01, 0x14, 0x01), (0x22, 0x0C, 0x01, 0x02),
    ]
    out = list(SYSEX_HDR)
    for q in p:
        out += q
    return out + [0xF7]


def read_patch(path):
    data = open(path, "rb").read()
    if data[:4] != bytes(SYSEX_HDR) or data[-1] != 0xF7:
        sys.exit(f"{path}: not a Mutant Brain / CV.OCD patch (F0 00 7F 15 ... F7)")
    return list(data)


def scenario(jitter_n, seed, patch=None, note=0x24, chan=1):
    """List of (label, cycle, bytes). Labels starting with '-' are not measured."""
    ms = 1000 * CYC_PER_US
    on, off = 0x90 | (chan - 1), 0x80 | (chan - 1)
    ev = [("-patch", 20 * ms, patch or default_patch())]
    t = 1500 * ms  # patch load blocks ~1 s (LED flash + EEPROM write)
    ev.append(("start", t, [0xFA]))
    tick = int(20.833 * ms)  # 120 BPM, 24 ppqn
    for k in range(24):
        ev.append(("clock", t + 2 * ms + k * tick, [0xF8]))
    base = t + 2 * ms + 24 * tick + 5 * ms
    # isolated raw-note gate and note-stack gate (CV + gate synced to DAC)
    ev.append((f"note {note} ch{chan}", base, [on, note, 0x64]))
    ev.append(("-off", base + 30 * ms, [off, note, 0x00]))
    ev.append(("note 60 ch1", base + 60 * ms, [0x90, 0x3C, 0x64]))
    ev.append(("-off", base + 90 * ms, [0x80, 0x3C, 0x00]))
    ev.append(("note 60 ch1 again", base + 120 * ms, [0x90, 0x3C, 0x64]))
    ev.append(("note-off via running status", base + 150 * ms, [0x3C, 0x00]))
    # collision: clock tick and note due at the same moment -> serialised on the wire
    ev.append((f"clock+note {note} same step", base + 200 * ms, [0xF8, on, note, 0x64]))
    ev.append(("-off", base + 230 * ms, [off, note, 0x00]))
    # chord: 4 notes at once
    ev.append(("chord 4 notes (last byte)", base + 280 * ms,
               [0x90, 0x24, 0x64, 0x90, 0x3C, 0x64, 0x90, 0x40, 0x64, 0x90, 0x43, 0x64]))
    ev.append(("-off", base + 320 * ms, [0x80, 0x24, 0, 0x80, 0x3C, 0, 0x80, 0x40, 0, 0x80, 0x43, 0]))
    t = base + 400 * ms
    rnd = random.Random(seed)
    for i in range(jitter_n):
        t += 25 * ms + rnd.randrange(0, 2 * ms)  # random phase vs 1 ms timer
        ev.append(("jitter note", t, [on, note, 0x64]))
        ev.append(("-off", t + 12 * ms, [off, note, 0x00]))
    return ev, t + 50 * ms


def build_script(events, end_cycle, logname):
    edges = []
    meta = []
    busy_until = 0
    for label, c, data in sorted(events, key=lambda e: e[1]):
        c = max(c, busy_until)  # a real MIDI out sends one byte after another
        e, frames, busy_until = uart_edges(c, data)
        edges += e
        meta.append((label, frames))
    edges.sort()
    out, last = [], 1
    for c, lvl in edges:
        if lvl != last:
            out.append((c, lvl))
            last = lvl
    body = ",\n".join(f"{c}, {l}" for c, l in out)
    script = f"""module library libgpsim_modules
module load pullup pu1
module load pullup pu2
node scl
node sda
attach scl portc0 pu1.pin
attach sda portc1 pu2.pin
stimulus asynchronous_stimulus
initial_state 1
start_cycle 0
{{ {body} }}
name midirx
end
node rxn
attach rxn portc5 midirx
break c {end_cycle}
log on {logname}
log w lata
log w ssp1con2
log w ssp1buf
run
quit
"""
    return script, meta


def parse_log(path):
    """Yield (cycle, reg, value) for logged writes."""
    cyc = None
    with open(path) as f:
        for line in f:
            if line.startswith("0x"):
                cyc = int(line.split()[0], 16)
            elif "Wrote:" in line and cyc is not None:
                parts = line.split()
                val = int(parts[1], 16)
                reg = parts[3].split("(")[0]
                yield cyc, reg, val


DAC_ADDR_BYTE = 0xC0   # MCP4728 at address 0x60 (A0), write: what Hexinverter's v4.20 sends


def dac_frames(log):
    """MCP4728 fast-write frames -> list of (cycle, [chA, chB, chC, chD]) (12-bit)."""
    out, cur = [], []
    for cyc, reg, val in log:
        if reg == "ssp1buf":
            cur.append(val)
        elif reg == "ssp1con2" and (val & 0x04):  # stop condition
            if len(cur) == 9 and cur[0] != DAC_ADDR_BYTE:
                raise SystemExit(f"DAC write to the wrong I2C address byte 0x{cur[0]:02X} "
                                 f"(the Mutant Brain's MCP4728 answers 0x{DAC_ADDR_BYTE:02X} only)")
            if len(cur) == 9:
                b = cur[1:]
                out.append((cyc, [((b[2 * i] & 0x0F) << 8) | b[2 * i + 1] for i in range(4)]))
            cur = []
    return out


MAC_MODULES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "macos", "libgpsim_modules.dylib.0")


def mac_modules():
    """Homebrew's gpsim is built --disable-shared, so `module library libgpsim_modules`
    (the I2C pull-ups) cannot load. Build the module library once from Homebrew's own
    static libgpsim_modules.a; gpsim finds it in the working directory."""
    if not os.path.exists(MAC_MODULES):
        os.makedirs(os.path.dirname(MAC_MODULES), exist_ok=True)
        pre = subprocess.run(["brew", "--prefix"], capture_output=True, text=True).stdout.strip() or "/opt/homebrew"
        glib = subprocess.run(["pkg-config", "--libs", "glib-2.0"], capture_output=True, text=True).stdout.split()
        subprocess.run(["clang++", "-dynamiclib", "-o", MAC_MODULES, "-Wl,-all_load",
                        os.path.join(pre, "lib", "libgpsim_modules.a"), "-undefined", "dynamic_lookup",
                        "-L" + os.path.join(pre, "lib"), "-lpopt"] + glib, check=True, capture_output=True)
    return MAC_MODULES


def prep(work, hexfile):
    """put the firmware (and on macOS the gpsim module library) into the gpsim work dir"""
    shutil.copy(hexfile, os.path.join(work, "fw.hex"))
    if sys.platform == "darwin":
        shutil.copy(mac_modules(), os.path.join(work, "libgpsim_modules.dylib.0"))


def simulate(hexfile, events, end_cycle, keep=None):
    """Run gpsim with timed MIDI events [(label, cycle, bytes)] -> (gate loads, dac frames)."""
    work = keep or tempfile.mkdtemp(prefix="mbsim_")
    os.makedirs(work, exist_ok=True)
    script, _ = build_script(events, end_cycle, "sim.log")
    open(os.path.join(work, "sim.stc"), "w").write(script)
    prep(work, hexfile)
    subprocess.run(["gpsim", "-i", "-p", "p16f1825", "-c", "sim.stc", "fw.hex"], cwd=work,
                   stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=3600)
    log = list(parse_log(os.path.join(work, "sim.log")))
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return gate_updates(log)[0], dac_frames(log)


def gate_updates(log):
    """Reconstruct shift-register loads -> list of (cycle, 16-bit gate word)."""
    lata_prev = 0
    bits = []
    loads = []
    i2c_stops = []
    for cyc, reg, val in log:
        if reg == "lata":
            rise_clk = (val & 0x10) and not (lata_prev & 0x10)
            rise_lat = (val & 0x20) and not (lata_prev & 0x20)
            if rise_clk:
                bits.append((val & 1, (val >> 1) & 1))
            if rise_lat:
                d = 0
                for i, (b1, b2) in enumerate(bits[-8:]):
                    d |= b1 << (7 - i)
                    d |= b2 << (15 - i)
                loads.append((cyc, d))
                bits = []
            if not (val & 0x20) and (lata_prev & 0x20):
                bits = []  # latch went low: new load starts
            lata_prev = val
        elif reg == "ssp1con2" and (val & 0x04):
            i2c_stops.append(cyc)
    return loads, i2c_stops


def run(hexfile, jitter_n, seed, keep, patch=None, note=0x24, chan=1):
    if not shutil.which("gpsim"):
        sys.exit("gpsim not found (Linux: apt install gpsim, macOS: brew install gpsim)")
    work = keep or tempfile.mkdtemp(prefix="mbsim_")
    os.makedirs(work, exist_ok=True)
    events, end = scenario(jitter_n, seed, patch, note, chan)
    logname = "sim.log"
    script, meta = build_script(events, end, logname)
    with open(os.path.join(work, "sim.stc"), "w") as f:
        f.write(script)
    prep(work, hexfile)
    r = subprocess.run(["gpsim", "-i", "-p", "p16f1825", "-c", "sim.stc", "fw.hex"],
                       cwd=work, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                       timeout=1800)
    logpath = os.path.join(work, logname)
    if not os.path.exists(logpath):
        sys.exit("gpsim produced no log:\n" + r.stdout[-2000:] + r.stderr[-2000:])
    loads, i2c_stops = gate_updates(parse_log(logpath))
    return meta, loads, i2c_stops, work


def report(meta, loads, i2c_stops):
    print(f"{'event':32s} {'wire(us)':>9s} {'fw(us)':>8s} {'total(us)':>9s}  gates changed")
    jit = []
    clk = []
    prev_word = 0
    li = 0
    for label, frames in meta:
        first_start = frames[0][1]
        last_end = frames[-1][2]
        # first gate load after the last byte of this event started
        while li < len(loads) and loads[li][0] < frames[-1][1]:
            prev_word = loads[li][1]
            li += 1
        if label.startswith("-"):
            continue
        if li >= len(loads) or loads[li][0] - last_end > WINDOW:
            if not label.startswith(("jitter", "clock")):
                print(f"{label:32s} {us(last_end - first_start):9.1f}        -         -  no gate change")
            continue
        cyc, word = loads[li]
        changed = [g + 1 for g, b in enumerate(GATE_BITS) if (word ^ prev_word) & b]
        wire = us(last_end - first_start)
        fw = us(cyc - last_end)
        tot = us(cyc - first_start)
        if label.startswith("jitter"):
            jit.append(fw)
            continue
        if label == "clock":
            clk.append(fw)
            continue
        print(f"{label:32s} {wire:9.1f} {fw:8.1f} {tot:9.1f}  {changed}")
    if clk:
        print(f"{'clock tick (x%d)' % len(clk):32s} {320.0:9.1f} {statistics.mean(clk):8.1f} "
              f"{320 + statistics.mean(clk):9.1f}  fw min/max {min(clk):.1f}/{max(clk):.1f}")
    if jit:
        print(f"\nnote gate, {len(jit)} random-phase notes: firmware time after last stop bit")
        print(f"  min {min(jit):.1f} us  mean {statistics.mean(jit):.1f} us  "
              f"max {max(jit):.1f} us  stdev {statistics.pstdev(jit):.1f} us")
        print(f"  => total from first MIDI byte: {960 + min(jit):.0f}..{960 + max(jit):.0f} us")
    if i2c_stops:
        print(f"\nDAC (MCP4728) I2C transfers seen: {len(i2c_stops)}")


def parse_step(text):
    """'@-10.4 90 3C 64 | @0 F8 99 24 64' -> [(offset_ms, [bytes]), ...]."""
    groups, cur, off = [], [], 0.0
    for tok in text.replace("|", " ").split():
        if tok.startswith("@"):
            if cur:
                groups.append((off, cur))
            cur, off = [], float(tok[1:])
        else:
            cur.append(int(tok, 16))
    if cur:
        groups.append((off, cur))
    return groups


def run_step(hexfile, patch, groups, repeats, seed, keep):
    """Send the same step (groups of MIDI bytes at ms offsets, e.g. from
    Octatrack micro timing) many times; time every gate's rising edge from
    offset 0 = the sequencer step."""
    ms = 1000 * CYC_PER_US
    rnd = random.Random(seed)
    ev = [("-patch", 20 * ms, patch or default_patch()), ("-start", 1500 * ms, [0xFA])]
    step = [b for _, g in groups for b in g]
    offs = []
    i = 0
    while i < len(step):  # note-offs for every note-on in the step
        if step[i] & 0xF0 == 0x90 and i + 2 < len(step):
            offs += [0x80 | (step[i] & 0x0F), step[i + 1], 0]
            i += 3
        else:
            i += 1
    starts = []
    t = 1600 * ms
    for k in range(repeats):
        t += 125 * ms + rnd.randrange(0, 2 * ms)
        starts.append(t)
        for off, g in sorted(groups):
            ev.append(("step", t + int(off * ms), g))
        if offs:
            ev.append(("-offs", t + 60 * ms, offs))
    end = t + 100 * ms
    work = keep or tempfile.mkdtemp(prefix="mbsim_")
    os.makedirs(work, exist_ok=True)
    script, _ = build_script(ev, end, "sim.log")
    open(os.path.join(work, "sim.stc"), "w").write(script)
    prep(work, hexfile)
    subprocess.run(["gpsim", "-i", "-p", "p16f1825", "-c", "sim.stc", "fw.hex"], cwd=work,
                   stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1800)
    loads, _ = gate_updates(parse_log(os.path.join(work, "sim.log")))
    per_gate = {}
    prev = 0
    li = 0
    for s in starts:
        while li < len(loads) and loads[li][0] < s:
            prev = loads[li][1]
            li += 1
        seen = set()
        lo = s + int(min(o for o, _ in groups) * ms)
        while li > 0 and loads[li - 1][0] >= lo:
            li -= 1
        prev = loads[li - 1][1] if li > 0 else 0
        j = li
        while j < len(loads) and loads[j][0] < s + 50 * ms:
            w = loads[j][1]
            for g, b in enumerate(GATE_BITS):
                if g not in seen and (w & b) and not (prev & b):
                    per_gate.setdefault(g + 1, []).append(us(loads[j][0] - s) / 1000)
                    seen.add(g)
            prev = w
            j += 1
    if not keep:
        shutil.rmtree(work, ignore_errors=True)
    return per_gate, len(step)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--step", help='one sequencer step as hex bytes, e.g. "F8 99 24 64 90 3C 64"; '
                                    '"@-5.2 ..." sends the following bytes 5.2 ms early (micro timing)')
    ap.add_argument("--repeats", type=int, default=40)
    ap.add_argument("--hex", required=True, help="firmware .hex (PIC16F1825)")
    ap.add_argument("--jitter", type=int, default=100, help="number of random-phase notes")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--keep", help="directory to keep gpsim script and log")
    ap.add_argument("--patch", help="your own patch .syx to load first (default: built-in test patch)")
    ap.add_argument("--note", type=int, default=36, help="MIDI note used for note tests (default 36)")
    ap.add_argument("--channel", type=int, default=1, help="MIDI channel 1-16 for note tests")
    a = ap.parse_args()
    patch = read_patch(a.patch) if a.patch else None
    if a.step:
        groups = parse_step(a.step)
        per_gate, n = run_step(os.path.abspath(a.hex), patch, groups, a.repeats, a.seed, a.keep)
        print(f"step = {n} bytes = {n * 0.32:.2f} ms on the wire; times relative to the step (@0):")
        for g in sorted(per_gate, key=lambda g: statistics.mean(per_gate[g])):
            v = per_gate[g]
            print(f"  gate {g:2d}: {statistics.mean(v):5.2f} ms  (min {min(v):.2f}, max {max(v):.2f}, n={len(v)})")
        return
    meta, loads, stops, work = run(os.path.abspath(a.hex), a.jitter, a.seed, a.keep,
                                   patch, a.note, a.channel)
    report(meta, loads, stops)
    if not a.keep:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
