#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Bake level-major ETC2 RGB8 mip chains. No encoder is needed on the target."""
import struct
import subprocess
import tempfile
from pathlib import Path


def payload(pkm, side):
    """Validate the encoder's dimensions and discard the PKM 1.0 container."""
    blocks = (side + 3) // 4
    padded = blocks * 4
    if len(pkm) != 16 + 8 * blocks**2 or pkm[:6] != b"PKM 10":
        raise ValueError(f"unexpected ETC1 block stream ({side}x{side})")
    # PKM header fields are big-endian, unlike the little-endian KTX below.
    if struct.unpack_from(">5H", pkm, 6) != (0, padded, padded, side, side):
        raise ValueError("encoder returned the wrong format or dimensions")
    return pkm[16:]


def ktx_payload(data, side):
    """Only the specific one-image little-endian KTX1 written by EtcTool."""
    if len(data) < 68 or data[:12] != b"\xabKTX 11\xbb\r\n\x1a\n":
        raise ValueError("expected KTX1")
    words = struct.unpack_from("<13I", data, 12)
    # 0x9274 is GL_COMPRESSED_RGB8_ETC2 and 0x1907 is GL_RGB.
    if words[:12] != (0x04030201, 0, 1, 0, 0x9274, 0x1907, side, side, 0, 0, 1, 1):
        raise ValueError(f"unexpected ETC2 KTX1 properties: {words[:12]}")
    pos = 64 + words[12]
    size = 8 * ((side + 3) // 4)**2
    if pos % 4 or len(data) != pos + 4 + size or struct.unpack_from("<I", data, pos)[0] != size:
        raise ValueError("unexpected length for KTX1 level")
    return data[pos+4:]


def encode_chain(rgb, side, faces, encoder, codec):
    # Only compressed builds need Pillow and the external host encoder.
    from PIL import Image

    if side <= 0 or side & (side - 1) or faces not in (1, 6) or len(rgb) != 3 * side**2 * faces:
        raise ValueError("expected one square texture or six square cube faces")
    stride = 3 * side**2
    images = [Image.frombytes("RGB", (side, side), rgb[i*stride:(i+1)*stride]) for i in range(faces)]
    chain = bytearray()
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        while True:
            for face, image in enumerate(images):
                src = root / f"{side}-{face}.png"
                image.save(src, compress_level=1)
                if codec == "etc2":
                    dst = src.with_suffix(".ktx")
                    cmd = [encoder, src, "-format", "RGB8", "-effort", "100",
                           "-jobs", "1", "-errormetric", "numeric", "-output", dst]
                    parse = ktx_payload
                else:
                    dst = src.with_suffix(".pkm")
                    cmd = [encoder, src, "--encode", "-o", dst]
                    parse = payload
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, timeout=120)
                chain.extend(parse(dst.read_bytes(), side))
            if side == 1:
                break
            side //= 2
            # Filter uncompressed parents; do not propagate ETC quantization.
            images = [im.resize((side, side), Image.Resampling.BOX) for im in images]
    return chain
