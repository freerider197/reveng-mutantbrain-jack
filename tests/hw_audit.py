#!/usr/bin/env python3
"""
hw_audit.py - compare what two firmwares write to the PIC's pins and
peripherals (every SFR gpsim can log), and the full I2C traffic to the DAC,
byte for byte. Run the original Mutant Brain v4.20 against a new build: any
hardware setting the simulator cannot judge (an I2C address, a pin, a
register value) shows up as a difference.

usage: hw_audit.py ORIGINAL.hex NEW.hex [PATCH.syx]
Expected differences for MB-ALIGN: Timer1/CCP1 (t1con, ccp1con, pie1 CCP1IE)
and the timing of writes; the values written must otherwise match.
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools/sim"))
import mbsim   # noqa: E402

MS = 4000
REGS = ("trisa trisc lata latc ansela anselc osccon apfcon0 apfcon1 option_reg wpua wpuc "
        "ssp1add ssp1con1 ssp1con2 ssp1con3 ssp1stat ssp1msk ssp1buf rcsta txsta spbrgl spbrgh baudcon "
        "intcon pie1 pie2 pie3 t1con t1gcon t2con pr2 t4con t6con ccp1con ccp2con ccp3con ccp4con "
        "fvrcon dacon0 dacon1 cm1con0 cm2con0 adcon0 adcon1 inlvla inlvlc srcon0 pwm1con ccp1as "
        "pstr1con cps0con0 mdcon clkrcon wdtcon bordcon").split()
TIMING = {"t1con", "ccp1con", "pie1", "intcon"}   # MB-ALIGN adds Timer1 + CCP1 compare
CPU = {"W", "status", "bsr", "pclath", "fsr0l", "fsr0h", "fsr1l", "fsr1h", "stkptr", "tosl", "tosh"}   # compiler, not hardware
PERIPH = {"trisc", "ssp1stat"}   # also changed by the MSSP itself while it drives the I2C pins


def run(hexfile, ev, end):
    work = tempfile.mkdtemp(prefix="hwaudit_")
    script, _ = mbsim.build_script(ev, end, "sim.log")
    script = script.replace("log w lata\n", "".join(f"log w {r}\n" for r in REGS))
    open(os.path.join(work, "sim.stc"), "w").write(script)
    mbsim.prep(work, hexfile)
    subprocess.run(["gpsim", "-i", "-p", "p16f1825", "-c", "sim.stc", "fw.hex"], cwd=work,
                   stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=3600)
    log = list(mbsim.parse_log(os.path.join(work, "sim.log")))
    shutil.rmtree(work, ignore_errors=True)
    gates = []
    for _, w in mbsim.gate_updates(log)[0]:
        if not gates or gates[-1] != w:
            gates.append(w)
    seq = {}
    for _, reg, val in log:
        s = seq.setdefault(reg, [])
        if not s or s[-1] != val:
            s.append(val)
    i2c, cur = [], []
    for _, reg, val in log:
        if reg == "ssp1buf":
            cur.append(val)
        elif reg == "ssp1con2" and val & 0x04 and cur:
            i2c.append(tuple(cur))
            cur = []
    return seq, i2c, gates


def main():
    orig, new = sys.argv[1], sys.argv[2]
    patch = list(open(sys.argv[3], "rb").read()) if len(sys.argv) > 3 else None
    ev = [("-p", 20 * MS, patch)] if patch else []
    t = 1500 * MS
    for ch in range(16):            # a note on every channel, then all off
        ev.append(("b", t, [0xF8, 0x90 | ch, 48 + ch, 0x64]))
        ev.append(("b", t + 60 * MS, [0x80 | ch, 48 + ch, 0]))
        t += 125 * MS
    end = t + 200 * MS
    a_seq, a_i2c, a_g = run(orig, ev, end)
    b_seq, b_i2c, b_g = run(new, ev, end)
    bad = 0
    print(f"{'register':12s} values written (deduplicated), original | new")
    for r in sorted(set(a_seq) | set(b_seq)):
        if r in ("ssp1buf", "ssp1con2", "lata") or r in CPU:   # I2C / gates compared below
            continue
        if r in PERIPH:      # firmware writes only the first value (init); the rest is the MSSP
            ok = a_seq.get(r, [None])[0] == b_seq.get(r, [None])[0]
            bad += not ok
            print(f"  {r:10s} {'same init value' if ok else 'DIFFERS at init':34s} "
                  f"{a_seq.get(r, [0])[0]:02X} | {b_seq.get(r, [0])[0]:02X}")
            continue
        same = a_seq.get(r) == b_seq.get(r)
        if not same and r not in TIMING:
            bad += 1
        flag = "same" if same else ("differs (expected: MB-ALIGN timer)" if r in TIMING else "DIFFERS")
        fmt = lambda v: " ".join(f"{x:02X}" for x in (v or [])[:12]) or "-"
        print(f"  {r:10s} {flag:34s} {fmt(a_seq.get(r))} | {fmt(b_seq.get(r))}")
    print(f"I2C frames: original {len(a_i2c)}, new {len(b_i2c)}")
    for i, (x, y) in enumerate(zip(a_i2c, b_i2c)):
        if x != y:
            bad += 1
            print(f"  frame {i} DIFFERS: {' '.join(f'{v:02X}' for v in x)} | {' '.join(f'{v:02X}' for v in y)}")
            break
    if len(a_i2c) != len(b_i2c):
        bad += 1
    print(f"gate words (shift register): original {len(a_g)}, new {len(b_g)}, "
          + ("same" if a_g == b_g else "DIFFER"))
    bad += a_g != b_g
    print("RESULT:", "PASS (same pins, registers and DAC traffic)" if not bad else f"FAIL ({bad} differences)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
