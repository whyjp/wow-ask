"""BLP2 → RGBA 디코더와 RGBA → PNG 인코더 (표준 라이브러리만). iconstore 의 Pillow 대체 경로.

지원: BLP2 type 1(색상), 압축 1(팔레트 + 알파 0/1/4/8비트), 2(DXT1/DXT3/DXT5), 3(BGRA 원본). mip 0 만 쓴다.
JPEG(type 0), BLP0/BLP1 은 지원하지 않는다(None). 아이콘은 64x64 DXT 가 대부분이다.
입력은 신뢰하지 않는다: 크기·오프셋을 모두 검사하고, 범위를 벗어나면 None.
"""
from __future__ import annotations

import struct
import zlib

MAX_DIM = 1024
HEADER = 148            # magic(4) + type(4) + 4바이트 플래그 + w,h(8) + mip 오프셋 16개 + mip 크기 16개
PALETTE = 1024          # 256 x BGRA


def _rgb565(v: int) -> tuple[int, int, int]:
    r, g, b = (v >> 11) & 0x1F, (v >> 5) & 0x3F, v & 0x1F
    return (r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)


def _color_table(block: bytes, four_always: bool, alpha_bit: bool):
    """DXT 색 블록(8바이트) → 4색 [(r,g,b,a)]."""
    c0v, c1v = struct.unpack_from("<HH", block, 0)
    c0, c1 = _rgb565(c0v), _rgb565(c1v)
    if four_always or c0v > c1v:
        c2 = tuple((2 * a + b) // 3 for a, b in zip(c0, c1))
        c3 = tuple((a + 2 * b) // 3 for a, b in zip(c0, c1))
        return [c0 + (255,), c1 + (255,), c2 + (255,), c3 + (255,)]
    c2 = tuple((a + b) // 2 for a, b in zip(c0, c1))
    return [c0 + (255,), c1 + (255,), c2 + (255,), (0, 0, 0, 0 if alpha_bit else 255)]


def _dxt(data: bytes, w: int, h: int, kind: str, alpha_bit: bool) -> bytearray | None:
    bw, bh = (w + 3) // 4, (h + 3) // 4
    bsize = 8 if kind == "dxt1" else 16
    if len(data) < bw * bh * bsize:
        return None
    out = bytearray(w * h * 4)
    off = 0
    for by in range(bh):
        for bx in range(bw):
            blk = data[off:off + bsize]
            off += bsize
            alphas = None
            if kind == "dxt3":
                bits = int.from_bytes(blk[:8], "little")
                alphas = [((bits >> (4 * i)) & 0xF) * 17 for i in range(16)]
                cblk = blk[8:]
            elif kind == "dxt5":
                a0, a1 = blk[0], blk[1]
                if a0 > a1:
                    pal = [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
                else:
                    pal = [a0, a1] + [((5 - i) * a0 + i * a1) // 5 for i in range(1, 5)] + [0, 255]
                bits = int.from_bytes(blk[2:8], "little")
                alphas = [pal[(bits >> (3 * i)) & 7] for i in range(16)]
                cblk = blk[8:]
            else:
                cblk = blk
            table = _color_table(cblk, kind != "dxt1", alpha_bit)
            idx = struct.unpack_from("<I", cblk, 4)[0]
            for i in range(16):
                x, y = bx * 4 + (i & 3), by * 4 + (i >> 2)
                if x >= w or y >= h:
                    continue
                r, g, b, a = table[(idx >> (2 * i)) & 3]
                if alphas is not None:
                    a = alphas[i]
                p = (y * w + x) * 4
                out[p:p + 4] = bytes((r, g, b, a))
    return out


def _palette(data: bytes, pal: bytes, w: int, h: int, depth: int) -> bytearray | None:
    n = w * h
    need = n + {0: 0, 1: (n + 7) // 8, 4: (n + 1) // 2, 8: n}.get(depth, -1)
    if depth not in (0, 1, 4, 8) or len(data) < need:
        return None
    out = bytearray(n * 4)
    for i in range(n):
        c = data[i] * 4
        b, g, r = pal[c], pal[c + 1], pal[c + 2]
        if depth == 0:
            a = 255
        elif depth == 1:
            a = 255 if (data[n + (i >> 3)] >> (i & 7)) & 1 else 0
        elif depth == 4:
            a = ((data[n + (i >> 1)] >> (4 * (i & 1))) & 0xF) * 17
        else:
            a = data[n + i]
        out[i * 4:i * 4 + 4] = bytes((r, g, b, a))
    return out


def decode_blp(blob: bytes) -> tuple[int, int, bytes] | None:
    """BLP2 → (w, h, RGBA 바이트). 지원하지 않거나 깨진 파일이면 None."""
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < HEADER or blob[:4] != b"BLP2":
        return None
    typ, comp, depth, atype, _mips, w, h = struct.unpack_from("<IBBBBII", blob, 4)
    if typ != 1 or not (1 <= w <= MAX_DIM and 1 <= h <= MAX_DIM):
        return None
    offs = struct.unpack_from("<16I", blob, 20)
    sizes = struct.unpack_from("<16I", blob, 84)
    o, s = offs[0], sizes[0]
    if o < HEADER or s == 0 or o + s > len(blob):
        return None
    data = bytes(blob[o:o + s])
    if comp == 1:
        if len(blob) < HEADER + PALETTE:
            return None
        rgba = _palette(data, bytes(blob[HEADER:HEADER + PALETTE]), w, h, depth)
    elif comp == 2:
        kind = {0: "dxt1", 1: "dxt3", 7: "dxt5"}.get(atype)
        rgba = _dxt(data, w, h, kind, depth > 0) if kind else None
    elif comp == 3:
        if len(data) < w * h * 4:
            return None
        rgba = bytearray(w * h * 4)
        for i in range(w * h):
            b, g, r, a = data[i * 4:i * 4 + 4]
            rgba[i * 4:i * 4 + 4] = bytes((r, g, b, a))
    else:
        return None
    return (w, h, bytes(rgba)) if rgba is not None else None


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def encode_png(w: int, h: int, rgba: bytes) -> bytes:
    """RGBA 8비트 PNG(필터 0, zlib)."""
    if len(rgba) != w * h * 4:
        raise ValueError("RGBA 길이가 크기와 맞지 않는다")
    stride = w * 4
    raw = b"".join(b"\x00" + rgba[y * stride:(y + 1) * stride] for y in range(h))
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 9))
            + _chunk(b"IEND", b""))


def blp_to_png(blob: bytes) -> bytes | None:
    d = decode_blp(blob)
    return encode_png(*d) if d else None
