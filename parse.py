#!/usr/bin/env python3

import sys


ID_BYTES: dict[int, str] = {
    0x01: "Global Settings",
    0x0b: "Input 1",
    0x0c: "Input 2",
    0x0d: "Input 3",
    0x0e: "Input 4",
    0x15: "CV Out 1",
    0x16: "CV Out 2",
    0x17: "CV Out 3",
    0x18: "CV Out 4",
    0x1F: "Gate Out 1",
    0x20: "Gate Out 2",
    0x21: "Gate Out 3",
    0x22: "Gate Out 4",
    0x23: "Gate Out 5",
    0x24: "Gate Out 6",
    0x25: "Gate Out 7",
    0x26: "Gate Out 8",
    0x27: "Gate Out 9",
    0x28: "Gate Out 10",
    0x29: "Gate Out 11",
    0x2A: "Gate Out 12",
}

COMP_BYTES: dict[int, str] = {
    0x0200: "default channel",
    0x0c01: "default trigger length",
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
