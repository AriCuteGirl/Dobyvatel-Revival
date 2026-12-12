#!/usr/bin/env python3
"""Give a TrueType font a new family name (name table IDs 1, 4, 6, 16).

    python3 rename_font.py IN.ttf OUT.ttf NEW_NAME [bold]

Used for the web build: the game's text fields ask for the fonts by their
export names ("aabasefont", "aabasefontbold"), so the fonts exported from
fonts.swf are renamed to match and handed to Ruffle as font sources.
"""
from __future__ import annotations

import struct
import sys


def checksum(data: bytes) -> int:
    data += b'\0' * (-len(data) % 4)
    return sum(struct.unpack(f'>{len(data) // 4}L', data)) & 0xFFFFFFFF


def build_name_table(family: str, bold: bool) -> bytes:
    style = 'Bold' if bold else 'Regular'
    names = {1: family, 2: style, 4: family,
             6: family.replace(' ', '') + ('-Bold' if bold else ''), 16: family, 17: style}
    records, strings = [], b''
    for name_id, text in sorted(names.items()):
        # Windows/Unicode BMP/English and Mac/Roman/English records.
        for platform, encoding, language, raw in (
                (3, 1, 0x409, text.encode('utf-16-be')),
                (1, 0, 0, text.encode('mac_roman', 'replace'))):
            records.append((platform, encoding, language, name_id, len(raw), len(strings)))
            strings += raw
    records.sort()
    header = struct.pack('>HHH', 0, len(records), 6 + 12 * len(records))
    body = b''.join(struct.pack('>6H', *r) for r in records)
    return header + body + strings


def rename(src: str, dst: str, family: str, bold: bool) -> None:
    font = open(src, 'rb').read()
    sfnt, num = struct.unpack('>LH', font[:6])
    tables = {}
    for i in range(num):
        tag, _sum, offset, length = struct.unpack('>4sLLL', font[12 + 16 * i: 28 + 16 * i])
        tables[tag] = font[offset: offset + length]
    tables[b'name'] = build_name_table(family, bold)
    if b'head' in tables:   # zero checkSumAdjustment before summing
        head = bytearray(tables[b'head']); head[8:12] = b'\0\0\0\0'; tables[b'head'] = bytes(head)
    tags = sorted(tables)
    count = len(tags)
    power = 1 << (count.bit_length() - 1)
    header = struct.pack('>LHHHH', sfnt, count, power * 16, power.bit_length() - 1, count * 16 - power * 16)
    offset = 12 + 16 * count
    directory, data = b'', b''
    for tag in tags:
        table = tables[tag]
        directory += struct.pack('>4sLLL', tag, checksum(table), offset + len(data), len(table))
        data += table + b'\0' * (-len(table) % 4)
    out = bytearray(header + directory + data)
    if b'head' in tables:
        adjust = (0xB1B0AFBA - checksum(bytes(out))) & 0xFFFFFFFF
        head_offset = offset + sum(len(tables[t]) + (-len(tables[t]) % 4) for t in tags[:tags.index(b'head')])
        out[head_offset + 8: head_offset + 12] = struct.pack('>L', adjust)
    open(dst, 'wb').write(out)


if __name__ == '__main__':
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    rename(sys.argv[1], sys.argv[2], sys.argv[3], len(sys.argv) == 5 and sys.argv[4] == 'bold')
