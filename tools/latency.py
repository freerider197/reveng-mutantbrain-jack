#!/usr/bin/env python3
"""
latency.py - measure how late the modular is versus the Octatrack, from a
stereo recording. Pure Python (stdlib only), any PCM WAV (16/24/32 bit).

Recording setup (see docs/latency.md):
  LEFT  = reference: an Octatrack audio track playing a click on the steps
  RIGHT = test: the Mutant Brain gate output (via attenuator) or the module
          audio, triggered by an Octatrack MIDI track on the SAME steps

Commands:
  analyze REC.wav [--bpm 120] [--threshold 0.2] [--swap] [--max-ms 60]
      prints per-hit delay, mean/median/jitter, and the Octatrack
      micro-timing to dial in (1 tick = 1/384 note = 625/BPM ms)
  click OUT.wav [--rate 44100]
      writes a short, very sharp click to load into the Octatrack
  selftest
      builds a synthetic recording with known delays and checks the analyzer
"""
import argparse
import math
import random
import statistics
import struct
import sys
import tempfile
import wave


def read_wav(path):
    with wave.open(path, "rb") as w:
        ch, sw, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if ch < 2:
        sys.exit("need a stereo file: left = reference, right = modular")
    full = float(1 << (8 * sw - 1))
    chans = [[] for _ in range(ch)]
    step = sw * ch
    for i in range(0, len(raw) - step + 1, step):
        for c in range(ch):
            b = raw[i + c * sw:i + (c + 1) * sw]
            if sw == 1:
                v = b[0] - 128
            elif sw == 2:
                v = struct.unpack("<h", b)[0]
            elif sw == 3:
                v = int.from_bytes(b, "little", signed=True)
            else:
                v = struct.unpack("<i", b)[0]
            chans[c].append(v / full)
    return rate, chans[0], chans[1]


def onsets(x, rate, threshold, holdoff_ms=40.0):
    """Sample index where |x| first crosses threshold*peak after a quiet gap."""
    peak = max(abs(v) for v in x) or 1.0
    thr = threshold * peak
    hold = int(rate * holdoff_ms / 1000)
    out, last = [], -hold
    for i, v in enumerate(x):
        if abs(v) >= thr and i - last >= hold:
            out.append(i)
        if abs(v) >= thr:
            last = i
    return out


def pair(ref, test, rate, max_ms):
    maxd = rate * max_ms / 1000
    res, j = [], 0
    for r in ref:
        while j < len(test) and test[j] < r - maxd:
            j += 1
        best = None
        for k in range(j, min(j + 4, len(test))):
            d = test[k] - r
            if abs(d) <= maxd and (best is None or abs(d) < abs(best)):
                best = d
        if best is not None:
            res.append((r, best))
    return res


def analyze(path, bpm, threshold, swap, max_ms):
    rate, L, R = read_wav(path)
    if swap:
        L, R = R, L
    ref, test = onsets(L, rate, threshold), onsets(R, rate, threshold)
    pairs = pair(ref, test, rate, max_ms)
    if not pairs:
        sys.exit(f"no matching hits (ref {len(ref)}, test {len(test)}); try --threshold or --swap")
    d = [p[1] * 1000 / rate for p in pairs]
    print(f"{path}: {rate} Hz, ref hits {len(ref)}, modular hits {len(test)}, paired {len(pairs)}")
    for (r, s), ms in list(zip(pairs, d))[:16]:
        print(f"  t={r / rate:8.3f}s  delay {ms:+7.2f} ms")
    if len(d) > 16:
        print(f"  ... {len(d) - 16} more")
    mean, med = statistics.mean(d), statistics.median(d)
    sd = statistics.pstdev(d)
    print(f"\nmean {mean:+.2f} ms  median {med:+.2f} ms  jitter(stdev) {sd:.2f} ms  "
          f"min {min(d):+.2f}  max {max(d):+.2f}  (1 sample = {1000 / rate:.3f} ms)")
    tick = 625.0 / bpm
    print(f"\nOctatrack micro timing @ {bpm} BPM: 1 tick = {tick:.2f} ms (track scale 2x: {tick / 2:.2f} ms)")
    for scale, t in (("1x", tick), ("2x", tick / 2)):
        n = round(med / t)
        print(f"  scale {scale}: move MIDI trigs {-n:+d}/384 -> residual {med - n * t:+.2f} ms")
    print("  (negative micro timing on step 1 is skipped on the very first pass after PLAY)")


def write_click(path, rate=44100):
    n = int(rate * 0.02)
    s = [0.0] * n
    s[0] = 0.98
    for i in range(1, 30):
        s[i] = 0.98 * math.exp(-i / 4.0) * (1 if i % 2 == 0 else -1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(v * 32767)) for v in s))
    print(f"wrote {path}")


def selftest():
    rate, bpm = 44100, 120
    step = 60 / bpm / 4
    rnd = random.Random(3)
    true = []
    n = int(rate * (step * 64 + 0.5))
    L, R = [0.0] * n, [0.0] * n
    for k in range(64):
        t = int((0.1 + k * step) * rate)
        dly = 4.2 + rnd.uniform(-0.3, 0.3)  # ms
        true.append(dly)
        td = t + int(dly * rate / 1000)
        for i in range(200):
            env = math.exp(-i / 30)
            L[t + i] += 0.8 * env * math.sin(i * 0.9)
            R[td + i] += 0.5 * env * math.sin(i * 0.4 + 0.3)
    for i in range(n):
        L[i] += rnd.gauss(0, 0.002)
        R[i] += rnd.gauss(0, 0.002)
    path = tempfile.mktemp(suffix=".wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<hh", int(a * 32767), int(b * 32767)) for a, b in zip(L, R)))
    analyze(path, bpm, 0.2, False, 60)
    print(f"\nTRUE mean {statistics.mean(true):+.2f} ms (analyzer should match within ~0.1 ms)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("analyze")
    s.add_argument("wav")
    s.add_argument("--bpm", type=float, default=120)
    s.add_argument("--threshold", type=float, default=0.2, help="fraction of channel peak (default 0.2)")
    s.add_argument("--swap", action="store_true", help="reference is on the RIGHT channel")
    s.add_argument("--max-ms", type=float, default=60, help="max |delay| to pair hits (default 60)")
    s = sub.add_parser("click")
    s.add_argument("wav")
    s.add_argument("--rate", type=int, default=44100)
    sub.add_parser("selftest")
    a = ap.parse_args()
    if a.cmd == "analyze":
        analyze(a.wav, a.bpm, a.threshold, a.swap, a.max_ms)
    elif a.cmd == "click":
        write_click(a.wav, a.rate)
    else:
        selftest()


if __name__ == "__main__":
    main()
