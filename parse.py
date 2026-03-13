#!/usr/bin/env python3

import sys


ID_BYTES: dict[int, str] = {
    0x01: "global settings",
    0x0b: "input 1",
    0x0c: "input 2",
    0x0d: "input 3",
    0x0e: "input 4",
    0x15: "CV out 1",
    0x16: "CV out 2",
    0x17: "CV out 3",
    0x18: "CV out 4",
    0x1F: "gate out 1",
    0x20: "gate out 2",
    0x21: "gate out 3",
    0x22: "gate out 4",
    0x23: "gate out 5",
    0x24: "gate out 6",
    0x25: "gate out 7",
    0x26: "gate out 8",
    0x27: "gate out 9",
    0x28: "gate out 10",
    0x29: "gate out 11",
    0x2A: "gate out 12",
}

COMP_BYTES: dict[int, str] = {
    0x0200: "default channel",
    0x0c01: "default trigger length",
}

PARAM_BYTES: dict[int, str] = {
    0x01: "input/cv/gate mode",
    0x02: "channel",
    0x03: "minimum note",
    0x04: "maximum note",
    0x05: "minimum velocity",
    # 0x06: "maximum velocity", ??? maybe this is valid?
    0x07: "pitch bend",
    0x08: "note mode",
    0x0b: "tick offset",
    0x0c: "trigger mode",
    0x0d: "switch point",
    0x0e: "transpose",
    0x0f: "output range",
    0x10: "voltage scheme",
}


def chunks(data, n):
    """chunks data into blocks of n size or less."""
    for i in range(0, len(data), n):
        yield data[i:i+n]


def read_block(block: bytes):
    id = block[0]
    print(bin(id))


def main():
    data: bytes = sys.stdin.buffer.read()

    blocks = list(chunks(data, 8))


if __name__ == "__main__":
    main()
