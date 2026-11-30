#!/usr/bin/env python3
"""
fwsyx.py - CV.OCD / Mutant Brain firmware SysEx tool (PIC16F1825).

Firmware update format (reverse engineered from hotchk155/cvocd.a release
files, verified word-for-word against cvocd_rev5.3 .hex):

  F0 00 7F 12 <seq> <64 data bytes> F7          70 bytes per message
    seq   : 1,2,..,127,1,2,..  (wraps 127 -> 1, never 0 for data)
    data  : 32 program words, each 14-bit word as (word >> 7, word & 0x7F)
    words are contiguous from program address 0x0000
  F0 00 7F 12 00 <64 x 00> F7                    end marker
  No checksum. Config words (0x8007/0x8008) are NOT transferred.
  Send with ~100 ms gap between messages (Mutant Brain manual).

Bootloader (github.com/hotchk155/MIDI-Bootloader, PIC16F1825/MIDI-Bootloader.c):
  enter: hold button at power-up (both LEDs on). Lives at 0x1E20-0x1FFF; it
  saves app words 0-3 to 0x1E21 and keeps its own reset vector, so app code
  must stay below 0x1E20 (7712 words). Only 0xFE (active sense) is ignored:
  ANY other stray byte (e.g. F8 clock from a sequencer) breaks the framing,
  so unplug everything else from the MIDI line while flashing.
  LEDs: success = LED1/LED2 alternate; error = LED2 blinks N times:
  2 bad header/end, 3 wrong sequence, 4 write into bootloader area.

Commands:
  info    FILE.syx                 summary of a firmware file
  decode  FILE.syx OUT.hex         firmware SysEx -> Intel HEX
  encode  FILE.hex OUT.syx         Intel HEX -> firmware SysEx
  verify  FILE.syx FILE.hex        compare words
  diff    A.(syx|hex) B.(syx|hex)  list differing words
  patch   IN.(hex|syx) OUT.(hex|syx) --i2c400   apply a known binary tweak
  send    FILE.syx --port NAME [--gap 0.1]       send with pacing (needs mido+python-rtmidi)

WARNING: flashing is at your own risk. Only flash a file made for YOUR
hardware. The Erica Synths edition has no firmware update mode.
"""
import argparse
import sys
import time

HDR = bytes([0xF0, 0x00, 0x7F, 0x12])
WORDS_PER_MSG = 32
BLANK = 0x3FFF
# Config words are never sent over SysEx; on the unit they come from the
# bootloader hex (MIDI-Bootloader rev5 / CV.OCD 5.3): INTOSC, WDT off, MCLR off, LVP off
BOOT_CONFIG = {0x8007: 0xFFA4, 0x8008: 0xDEFF}
BOOT_START = 0x1E20  # hotchk155 MIDI-Bootloader lives at 0x1E20-0x1FFF (+ words 0-3 redirected)


def read_hex(path):
    mem, base = {}, 0
    for line in open(path):
        line = line.strip()
        if not line.startswith(":"):
            continue
        b = bytes.fromhex(line[1:])
        n, addr, typ, data = b[0], (b[1] << 8) | b[2], b[3], b[4:4 + b[0]]
        if (sum(b) & 0xFF) != 0:
            sys.exit(f"{path}: bad checksum in line {line}")
        if typ == 4:
            base = ((data[0] << 8) | data[1]) << 16
        elif typ == 0:
            for i in range(0, n, 2):
                mem[(base + addr + i) // 2] = data[i] | (data[i + 1] << 8)
    return mem


def write_hex(path, mem):
    lines = [":020000040000FA"]
    addrs = sorted(a for a in mem if a < 0x8000)
    i = 0
    while i < len(addrs):
        start = addrs[i]
        run = [start]
        while i + len(run) < len(addrs) and addrs[i + len(run)] == start + len(run) and len(run) < 8:
            run.append(start + len(run))
        data = b"".join(bytes([mem[a] & 0xFF, mem[a] >> 8]) for a in run)
        ba = start * 2
        rec = bytes([len(data), (ba >> 8) & 0xFF, ba & 0xFF, 0]) + data
        lines.append(":" + (rec + bytes([(-sum(rec)) & 0xFF])).hex().upper())
        i += len(run)
    cfg = {a: v for a, v in mem.items() if a >= 0x8000}
    if cfg:
        lines.append(":020000040001F9")
        for a, v in sorted(cfg.items()):
            ba = (a * 2) & 0xFFFF
            rec = bytes([2, ba >> 8, ba & 0xFF, 0, v & 0xFF, v >> 8])
            lines.append(":" + (rec + bytes([(-sum(rec)) & 0xFF])).hex().upper())
    lines.append(":00000001FF")
    open(path, "w").write("\n".join(lines) + "\n")


def split_sysex(data):
    msgs, cur = [], None
    for b in data:
        if b == 0xF0:
            cur = [b]
        elif cur is not None:
            cur.append(b)
            if b == 0xF7:
                msgs.append(bytes(cur))
                cur = None
    return msgs


def read_syx(path):
    """Return (words dict, info dict)."""
    msgs = split_sysex(open(path, "rb").read())
    words, info = {}, {"messages": len(msgs), "end_marker": False, "problems": []}
    n = 0
    for m in msgs:
        if m[:4] != HDR:
            info["problems"].append(f"foreign message header {m[:4].hex(' ')}")
            continue
        if len(m) != 70:
            info["problems"].append(f"message length {len(m)} (expected 70)")
            continue
        seq, pl = m[4], m[5:-1]
        if seq == 0:
            info["end_marker"] = True
            continue
        if seq != (n % 127) + 1:
            info["problems"].append(f"sequence {seq} at block {n}, expected {(n % 127) + 1}")
        for j in range(WORDS_PER_MSG):
            words[n * WORDS_PER_MSG + j] = (pl[2 * j] << 7) | pl[2 * j + 1]
        n += 1
    info["blocks"] = n
    return words, info


def encode(mem):
    app = {a: v for a, v in mem.items() if a < 0x8000}
    # XC8/MPLAB X "double reset vector": MOVLP 0; GOTO 2; MOVLP hi; GOTO start.
    # The bootloader keeps its own words 0-3, so collapse it (as HexToSyx does).
    if app.get(0) == 0x3180 and app.get(1) == 0x2802:
        app[0], app[1] = app.get(2, BLANK), app.get(3, BLANK)
        print("reformatted XC8 double reset vector", file=sys.stderr)
    over = [a for a, v in app.items() if a >= BOOT_START and v != BLANK]
    if over:
        sys.exit(f"refusing: code at 0x{min(over):04X}+ overlaps the bootloader (app must end below 0x{BOOT_START:04X}); "
                 "the bootloader would reject it with error blink x4")
    top = max(a for a, v in app.items() if v != BLANK) + 1
    nblk = (top + WORDS_PER_MSG - 1) // WORDS_PER_MSG
    out = bytearray()
    for n in range(nblk):
        out += HDR + bytes([(n % 127) + 1])
        for j in range(WORDS_PER_MSG):
            w = app.get(n * WORDS_PER_MSG + j, BLANK)
            out += bytes([(w >> 7) & 0x7F, w & 0x7F])
        out += b"\xF7"
    out += HDR + bytes([0]) + bytes(64) + b"\xF7"
    return bytes(out)


def load_any(path):
    if path.lower().endswith(".syx"):
        return read_syx(path)[0]
    return {a: v for a, v in read_hex(path).items() if a < 0x8000}


# --- binary tweaks ---------------------------------------------------------
# Each tweak: (description, search pattern (None = wildcard), {offset: new word})
TWEAKS = {
    "i2c400": ("DAC I2C clock 200 kHz -> 400 kHz (SSP1ADD 19 -> 9): faster CV update, "
               "note-stack gates open ~0.2 ms sooner",
               [0x1794, 0x3013, 0x0092], {1: 0x3009}),
}


def apply_tweak(mem, name):
    desc, pat, repl = TWEAKS[name]
    top = max(a for a in mem if a < 0x8000)
    hits = [a for a in range(top) if all(p is None or mem.get(a + i, BLANK) == p for i, p in enumerate(pat))]
    if len(hits) != 1:
        sys.exit(f"tweak {name}: pattern found {len(hits)} times (need exactly 1) - firmware differs")
    for off, w in repl.items():
        print(f"  {name}: word 0x{hits[0] + off:04X}: 0x{mem[hits[0] + off]:04X} -> 0x{w:04X}")
        mem[hits[0] + off] = w
    return mem


def cmd_send(path, port, gap):
    try:
        import mido
    except ImportError:
        sys.exit("needs: pip install mido python-rtmidi   (or use SysEx Librarian / MIDI-OX "
                 f"with {int(gap * 1000)} ms delay between messages)")
    msgs = split_sysex(open(path, "rb").read())
    names = mido.get_output_names()
    match = [n for n in names if port.lower() in n.lower()]
    if not match:
        sys.exit(f"no MIDI output matching '{port}'. available: {names}")
    with mido.open_output(match[0]) as out:
        for i, m in enumerate(msgs):
            out.send(mido.Message("sysex", data=list(m[1:-1])))
            print(f"\r{i + 1}/{len(msgs)}", end="", flush=True)
            time.sleep(gap)
    print("\ndone - power-cycle the module")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("info"); s.add_argument("syx")
    s = sub.add_parser("decode"); s.add_argument("syx"); s.add_argument("out")
    s.add_argument("--no-config", action="store_true", help="don't add the bootloader's config words")
    s = sub.add_parser("encode"); s.add_argument("hex"); s.add_argument("out")
    s = sub.add_parser("verify"); s.add_argument("syx"); s.add_argument("hex")
    s = sub.add_parser("diff"); s.add_argument("a"); s.add_argument("b")
    s = sub.add_parser("patch"); s.add_argument("inp"); s.add_argument("out")
    for k, (d, _, _) in TWEAKS.items():
        s.add_argument("--" + k, action="store_true", help=d)
    s = sub.add_parser("send"); s.add_argument("syx"); s.add_argument("--port", required=True)
    s.add_argument("--gap", type=float, default=0.1)
    a = ap.parse_args()

    if a.cmd == "info":
        w, info = read_syx(a.syx)
        used = [k for k, v in w.items() if v != BLANK]
        print(f"messages {info['messages']}, data blocks {info['blocks']}, words {len(w)}, "
              f"end marker {'yes' if info['end_marker'] else 'NO'}")
        if used:
            print(f"program range 0x0000-0x{max(w):04X}, last non-blank word 0x{max(used):04X}")
            print(f"reset vector: {w.get(0, 0):04X} {w.get(1, 0):04X}  "
                  f"(movlp/goto -> 0x{((w.get(0, 0) & 0x7F) << 8) + (w.get(1, 0) & 0x7FF):04X})")
        for p in info["problems"][:10]:
            print("problem:", p)
    elif a.cmd == "decode":
        w, _ = read_syx(a.syx)
        mem = {k: v for k, v in w.items() if v != BLANK}
        if not a.no_config:
            mem.update(BOOT_CONFIG)  # so the .hex runs in gpsim / on a programmer
        write_hex(a.out, mem)
        print(f"wrote {a.out}" + ("" if a.no_config else " (+ bootloader config words FFA4/DEFF)"))
    elif a.cmd == "encode":
        open(a.out, "wb").write(encode(read_hex(a.hex)))
        print(f"wrote {a.out}")
    elif a.cmd in ("verify", "diff"):
        A, B = load_any(a.syx if a.cmd == "verify" else a.a), load_any(a.hex if a.cmd == "verify" else a.b)
        keys = sorted(set(A) | set(B))
        d = [(k, A.get(k, BLANK), B.get(k, BLANK)) for k in keys if A.get(k, BLANK) != B.get(k, BLANK)]
        print(f"{len(keys)} words compared, {len(d)} differ")
        for k, x, y in d[:50]:
            print(f"  0x{k:04X}: {x:04X} vs {y:04X}")
        sys.exit(1 if d and a.cmd == "verify" else 0)
    elif a.cmd == "patch":
        mem = read_hex(a.inp) if not a.inp.lower().endswith(".syx") else read_syx(a.inp)[0]
        chosen = [k for k in TWEAKS if getattr(a, k)]
        if not chosen:
            sys.exit("choose at least one tweak: " + ", ".join("--" + k for k in TWEAKS))
        for k in chosen:
            apply_tweak(mem, k)
        if a.out.lower().endswith(".syx"):
            open(a.out, "wb").write(encode(mem))
        else:
            write_hex(a.out, mem)
        print(f"wrote {a.out}")
    elif a.cmd == "send":
        cmd_send(a.syx, a.port, a.gap)


if __name__ == "__main__":
    main()
