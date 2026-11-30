#!/usr/bin/env python3
"""
mbsyx.py - Mutant Brain / CV.OCD patch tool.

The patch format is the CV.OCD one (the Mutant Brain is a licensed CV.OCD):
  F0 00 7F 15  [obj param valH valL] ...  F7
Every 4-byte frame is passed straight to the firmware's nrpn() handler, so
the SAME 4 values can also be sent live as MIDI NRPN, on ANY channel:
  CC99=obj  CC98=param  CC6=valH  CC38=valL   (applied when CC38 arrives)
Live NRPN changes are NOT saved; send obj 01 param 64 (100) to save.
A SysEx patch is always saved, and freezes the module for ~1 s + EEPROM write.

Commands:
  decode PATCH.syx                 human readable listing (+ unknown frames)
  build  CONFIG.json OUT.syx       make a patch from a JSON config
  nrpn   CONFIG.json OUT.mid       same config as live NRPN CCs (Standard MIDI File)
         [--channel N] [--save]    (also prints the raw bytes)
  raw    OUT.syx "1f 01 14 06" ... make a patch from raw frames (for experiments)
  example                          print an example JSON config

All names/values below come from the CV.OCD firmware source (cvocd.h, cv.c,
gate.c, stack.c, global.c). Values marked HIDDEN are accepted by the
firmware but not offered by the official editor - test on your unit.
"""
import json
import sys

HDR = [0xF0, 0x00, 0x7F, 0x15]

OBJ = {0x01: "global"}
OBJ.update({0x0B + i: f"input{i + 1}" for i in range(4)})
OBJ.update({0x15 + i: f"cv{'ABCD'[i]}" for i in range(4)})
OBJ.update({0x1F + i: f"gate{i + 1}" for i in range(12)})
OBJ_BY_NAME = {v: k for k, v in OBJ.items()}
for i in range(4):
    OBJ_BY_NAME[f"cv{i + 1}"] = 0x15 + i

PARAM = {0x01: "source", 0x02: "channel", 0x03: "note_min", 0x04: "note_max",
         0x05: "velocity_min", 0x07: "bend_range", 0x08: "priority",
         0x0B: "tick_offset", 0x0C: "duration", 0x0D: "threshold",
         0x0E: "transpose", 0x0F: "volts", 0x10: "scheme", 0x11: "slew_time", 0x20: "align_hold",
         0x62: "cal_scale", 0x63: "cal_offset", 0x64: "save"}

PRIORITY = {"last": 0, "lowest": 1, "highest": 3, "cycle2": 6, "cycle3": 7,
            "cycle4": 8, "chord2": 9, "chord3": 10, "chord4": 11,
            "para": 12, "para_release": 13}          # para* = HIDDEN (v5 source)
PRIORITY_NAME = {v: k for k, v in PRIORITY.items()}
SCHEME = {"v/oct": 0, "hz/v": 1, "1.2v/oct": 2}

CV_SRC = {0x00: "off", 0x02: "cc", 0x04: "pitchbend", 0x05: "aftertouch",
          0x14: "bpm (removed in CV.OCD v4+)", 0x7F: "fixed voltage"}
GATE_SRC = {0x00: "off", 0x01: "note", 0x02: "cc_above", 0x03: "cc_below",
            0x14: "clock", 0x15: "clock_running", 0x16: "running",
            0x17: "start", 0x19: "stop", 0x1A: "start_stop"}
STACK_GATE = {0: "all_notes_off", 1: "note1", 2: "note2", 3: "note3", 4: "note4", 5: "any_note"}
STACK_CV = {1: "note1", 2: "note2", 3: "note3", 4: "note4", 20: "velocity"}


def chan_val(c):
    if c in ("omni", "all"):
        return 0x01, 0x00
    if c in ("global", "default", None):
        return 0x02, 0x00
    c = int(c)
    if not 1 <= c <= 16:
        raise ValueError(f"channel {c}")
    return 0x00, c


def chan_txt(h, l):
    return {0x01: "omni", 0x02: "global"}.get(h, f"ch{l}")


def dur_val(d):
    if d == "gate":
        return 0x00, 0x00
    if d in ("global", "default", None):
        return 0x02, 0x00
    if d == "retrig":
        return 0x03, 0x00
    d = int(d)
    if not 1 <= d <= 127:
        raise ValueError(f"trigger ms {d} (1..127)")
    return 0x01, d


def describe(o, p, h, l):
    obj = OBJ.get(o, f"obj{o:02x}?")
    pn = PARAM.get(p, f"param{p:02x}?")
    v = f"{h:02x}{l:02x}"
    if p == 0x02:
        v = chan_txt(h, l)
    elif p == 0x0C:
        v = {0: "gate", 2: "global", 3: "retrig"}.get(h, f"{l} ms")
    elif obj.startswith("input") and p == 0x08:
        v = PRIORITY_NAME.get(l, f"{l}?")
    elif p in (0x03, 0x04):
        v = f"note {l}"
    elif p == 0x0E:
        v = f"{l - 64:+d} semitones"
    elif p == 0x0F:
        v = f"{l} V" + ("" if l in (1, 5, 8) else " (HIDDEN range)")
    elif p == 0x10:
        v = {0: "V/oct", 1: "Hz/V", 2: "1.2V/oct"}.get(l, "?")
    elif p == 0x01 and obj.startswith("cv"):
        v = (f"input{h - 0x0A} {STACK_CV.get(l, l)}" if 0x0B <= h <= 0x0E
             else CV_SRC.get(h, f"{h:02x}?") + (f" cc#{l}" if h == 0x02 else ""))
    elif p == 0x01 and obj.startswith("gate"):
        if 0x0B <= h <= 0x0E:
            v = f"input{h - 0x0A} {STACK_GATE.get(l, l)}"
        else:
            v = GATE_SRC.get(h, f"{h:02x}?")
            if h == 0x01:
                v += f" {l}"
            elif h in (0x02, 0x03):
                v += f" cc#{l}"
            elif h in (0x14, 0x15):
                v += f" every {l or 6} ticks (24ppqn)"
    elif p == 0x01 and obj.startswith("input"):
        v = "(editor flag, ignored by firmware)"
    elif p == 0x20:
        v = f"{l / 10:.1f} ms (MB-ALIGN firmware)" if l else "off"
    elif p in (0x05, 0x07, 0x0B, 0x0D, 0x62, 0x63):
        v = str(l)
    return f"{obj:8s} {pn:12s} {v}"


def frames_from_syx(data):
    if list(data[:4]) != HDR or data[-1] != 0xF7:
        raise SystemExit("not a patch (F0 00 7F 15 ... F7)")
    body = data[4:-1]
    if len(body) % 4:
        raise SystemExit("body length not a multiple of 4")
    return [tuple(body[i:i + 4]) for i in range(0, len(body), 4)]


def build_frames(cfg):
    F = []
    g = cfg.get("global", {})
    if "channel" in g:
        F.append((0x01, 0x02) + chan_val(g["channel"]))
    if "trigger_ms" in g:
        F.append((0x01, 0x0C, 0x01, int(g["trigger_ms"])))
    if "align_hold_ms" in g:  # MB-ALIGN firmware only: fire every output at step + hold
        F.append((0x01, 0x20, 0x00, max(0, min(60, round(float(g["align_hold_ms"]) * 10)))))

    for name, c in cfg.get("inputs", {}).items():
        o = OBJ_BY_NAME["input" + str(name).replace("input", "")]
        if "channel" in c:
            F.append((o, 0x02) + chan_val(c["channel"]))
        for key, p in (("note_min", 3), ("note_max", 4), ("velocity_min", 5), ("bend_range", 7)):
            if key in c:
                F.append((o, p, 0, int(c[key])))
        if "priority" in c:
            F.append((o, 0x08, 0, PRIORITY[c["priority"]]))

    for name, c in cfg.get("cv", {}).items():
        o = OBJ_BY_NAME["cv" + str(name).replace("cv", "")]
        s = c.get("source", "off")
        if s.startswith("input"):
            what = c.get("output", "note1")
            F.append((o, 0x01, 0x0A + int(s[5:]), {v: k for k, v in STACK_CV.items()}[what]))
            if what != "velocity":
                F.append((o, 0x10, 0, SCHEME[c.get("scheme", "v/oct")]))
                F.append((o, 0x0E, 0, 64 + int(c.get("transpose", 0))))
        elif s == "cc":
            F.append((o, 0x01, 0x02, int(c["cc"])))
        elif s in ("pitchbend", "aftertouch", "fixed", "off"):
            F.append((o, 0x01, {"pitchbend": 4, "aftertouch": 5, "fixed": 0x7F, "off": 0}[s], 0))
        else:
            raise SystemExit(f"cv{name}: unknown source {s}")
        if s in ("cc", "pitchbend", "aftertouch") and "channel" in c:
            F.append((o, 0x02) + chan_val(c["channel"]))
        if "volts" in c:
            F.append((o, 0x0F, 0, int(c["volts"])))
        if "cal_scale" in c:
            F.append((o, 0x62, 0, int(c["cal_scale"])))
        if "cal_offset" in c:
            F.append((o, 0x63, 0, int(c["cal_offset"])))

    for name, c in cfg.get("gates", {}).items():
        o = OBJ_BY_NAME["gate" + str(name).replace("gate", "")]
        s = c.get("source", "off")
        if s.startswith("input"):
            ev = {v: k for k, v in STACK_GATE.items()}[c.get("event", "note1")]
            F.append((o, 0x01, 0x0A + int(s[5:]), ev))
        elif s == "note":
            F.append((o, 0x01, 0x01, int(c["note"])))
            F.append((o, 0x02) + chan_val(c.get("channel", "global")))
            F.append((o, 0x04, 0, int(c.get("note_max", 0))))
            F.append((o, 0x05, 0, int(c.get("velocity_min", 1))))
        elif s in ("cc_above", "cc_below"):
            F.append((o, 0x01, 2 if s == "cc_above" else 3, int(c["cc"])))
            F.append((o, 0x02) + chan_val(c.get("channel", "global")))
            F.append((o, 0x0D, 0, int(c.get("threshold", 64))))
        elif s in ("clock", "clock_running"):
            F.append((o, 0x01, 0x14 if s == "clock" else 0x15, int(c.get("ticks", 6))))
            F.append((o, 0x0B, 0, int(c.get("tick_offset", 0))))
        elif s in ("running", "start", "stop", "start_stop", "off"):
            F.append((o, 0x01, {"running": 0x16, "start": 0x17, "stop": 0x19,
                                "start_stop": 0x1A, "off": 0}[s], 0))
        else:
            raise SystemExit(f"gate{name}: unknown source {s}")
        if s != "off":
            F.append((o, 0x0C) + dur_val(c.get("trigger", "global")))
    return F


def to_syx(frames):
    out = list(HDR)
    for f in frames:
        if any(not 0 <= b <= 0x7F for b in f):
            raise SystemExit(f"frame {f} has a byte > 0x7F")
        out += f
    return bytes(out + [0xF7])


def to_nrpn(frames, chan=1, save=False):
    st = 0xB0 | (chan - 1)
    if save:
        frames = list(frames) + [(0x01, 0x64, 0, 0)]
    msgs = []
    for o, p, h, l in frames:
        msgs += [[st, 99, o], [st, 98, p], [st, 6, h], [st, 38, l]]
    return msgs


def write_smf(path, msgs, gap_ticks=10):
    """Type-0 SMF, 96 ppqn, 120 BPM: one CC every ~5 ms."""
    trk = bytearray()
    for i, m in enumerate(msgs):
        trk += bytes([0 if i == 0 else gap_ticks]) + bytes(m)
    trk += b"\x00\xFF\x2F\x00"
    hdr = b"MThd" + (6).to_bytes(4, "big") + (0).to_bytes(2, "big") + (1).to_bytes(2, "big") + (96).to_bytes(2, "big")
    open(path, "wb").write(hdr + b"MTrk" + len(trk).to_bytes(4, "big") + trk)


EXAMPLE = {
    "global": {"channel": 1, "trigger_ms": 10},
    "inputs": {"1": {"channel": 1, "note_min": 48, "note_max": 96, "velocity_min": 1,
                     "bend_range": 2, "priority": "last"}},
    "cv": {"A": {"source": "input1", "output": "note1", "scheme": "v/oct", "transpose": 0},
           "B": {"source": "input1", "output": "velocity", "volts": 5},
           "C": {"source": "cc", "cc": 1, "channel": 1, "volts": 5},
           "D": {"source": "off"}},
    "gates": {"1": {"source": "input1", "event": "note1", "trigger": "gate"},
              "5": {"source": "clock", "ticks": 6, "tick_offset": 0, "trigger": 5},
              "6": {"source": "start", "trigger": 5},
              "7": {"source": "note", "note": 36, "channel": 10, "trigger": 5},
              "8": {"source": "note", "note": 38, "channel": 10, "trigger": 5}},
}


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd = a[0]
    if cmd == "decode":
        fr = frames_from_syx(open(a[1], "rb").read())
        for f in fr:
            print(f"{f[0]:02x} {f[1]:02x} {f[2]:02x}{f[3]:02x}   {describe(*f)}")
        print(f"{len(fr)} frames")
    elif cmd == "build":
        fr = build_frames(json.load(open(a[1])))
        open(a[2], "wb").write(to_syx(fr))
        print(f"wrote {a[2]} ({len(fr)} frames)")
    elif cmd == "nrpn":
        chan = int(a[a.index("--channel") + 1]) if "--channel" in a else 1
        fr = build_frames(json.load(open(a[1])))
        msgs = to_nrpn(fr, chan, "--save" in a)
        write_smf(a[2], msgs)
        print(f"wrote {a[2]} ({len(msgs)} CC messages on ch{chan})")
        for m in msgs[:8]:
            print(" ".join(f"{b:02X}" for b in m))
        print("...")
    elif cmd == "raw":
        fr = [tuple(int(x, 16) for x in s.split()) for s in a[2:]]
        for f in fr:
            print(describe(*f))
        open(a[1], "wb").write(to_syx(fr))
        print(f"wrote {a[1]}")
    elif cmd == "example":
        print(json.dumps(EXAMPLE, indent=2))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
