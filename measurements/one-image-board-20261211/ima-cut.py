#!/usr/bin/env python3
"""ima-cut.py: keep the first N entries of a binary IMA list.

usage: ima-cut.py LIST N OUT

Each entry of binary_runtime_measurements is: PCR (u32), template digest,
template name length (u32), template name, template data length (u32),
template data. The digest is SHA-1 (20 bytes) or SHA-256 (32 bytes); the
script takes the size that parses the whole list to its last byte, and
refuses the list if neither does.
"""
import struct
import sys


def entries(b, dlen):
    o, out = 0, []
    while o < len(b):
        start = o
        if o + 4 + dlen + 4 > len(b):
            return None
        o += 4 + dlen
        (nlen,) = struct.unpack_from("<I", b, o)
        o += 4 + nlen
        if o + 4 > len(b):
            return None
        (tlen,) = struct.unpack_from("<I", b, o)
        o += 4 + tlen
        if o > len(b):
            return None
        out.append((start, o))
    return out


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    src, n, dst = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    b = open(src, "rb").read()
    for dlen in (20, 32):
        e = entries(b, dlen)
        if e:
            break
    else:
        sys.exit("the list does not parse with a 20- or 32-byte digest")
    if n >= len(e):
        sys.exit(f"the list has {len(e)} entries, not more than {n}")
    open(dst, "wb").write(b[: e[n - 1][1]])
    print(f"{len(e)} entries ({dlen}-byte digests), kept {n}: {e[n - 1][1]} of {len(b)} bytes")


if __name__ == "__main__":
    main()
