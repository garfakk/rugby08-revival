"""
shared/ea_memcard.py — the container of the game's save files
================================================================
Profiles (.pro), tournaments (.tmt) and rosters (.ros) are written by EA's
memory-card library as a 0x1C-byte header and one payload:

  +0x00 u32 magic 0x4D433032 ("20CM" on disk)
  +0x04 u32 total file size
  +0x08 u32 len1 (0)          +0x0C u32 len2 = payload size
  +0x10 u32 crc of payload 1  +0x14 u32 crc of the payload
  +0x18 u32 crc of the header bytes 0x00..0x17
  +0x1C payload

CRC: MSB-first CRC-32, polynomial 0x04C11DB7 (reR08 docs/findings/
2026-09-18-profile-pro-save-system.md).
"""
import struct

MAGIC = 0x4D433032
HEADER = 0x1C

_CRC_TABLE = []
for _i in range(256):
    _c = _i << 24
    for _ in range(8):
        _c = ((_c << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if _c & 0x80000000 else (_c << 1) & 0xFFFFFFFF
    _CRC_TABLE.append(_c)


def crc(data: bytes) -> int:
    if len(data) < 4:
        return 0
    table = _CRC_TABLE
    acc = ~int.from_bytes(data[:4], "big") & 0xFFFFFFFF
    for byte in data[4:]:
        acc = (((acc << 8) | byte) & 0xFFFFFFFF) ^ table[acc >> 24]
    return ~acc & 0xFFFFFFFF


def pack(payload: bytes) -> bytes:
    """Payload -> complete save file with valid CRCs."""
    size = len(payload)
    header = struct.pack("<6I", MAGIC, HEADER + size, 0, size, 0, crc(payload))
    return header + struct.pack("<I", crc(header)) + bytes(payload)


def unpack(raw: bytes, size=None, check_payload=True):
    """Payload of a save file, or None when the header is not valid. Rosters
    edited by hand keep the old payload CRC and the game still loads them:
    pass check_payload=False for those."""
    if len(raw) < HEADER:
        return None
    magic, total, len1, len2, _crc1, crc2, header_crc = struct.unpack_from("<7I", raw, 0)
    if magic != MAGIC or total != len(raw) or len1 != 0 or HEADER + len2 != len(raw):
        return None
    if size is not None and len2 != size:
        return None
    if crc(raw[:0x18]) != header_crc:
        return None
    payload = raw[HEADER:]
    if check_payload and crc(payload) != crc2:
        return None
    return bytes(payload)
