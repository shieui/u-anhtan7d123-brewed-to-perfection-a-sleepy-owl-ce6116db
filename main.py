#!/usr/bin/env python3
"""Brewed to Perfection: A Sleepy Owl Barista's First Latte Art.

Copy-only entrypoint: the artwork ships as a separate file (art.jpg)
beside this program, and running it writes that image to
/output/entry.png for the make.fun gate (whole PNG or JPEG, at most
1 MiB, 1024x1024 pixels).

The artwork bytes are validated before copying: JPEG magic and end
marker, dimensions parsed from the JPEG SOF segment, and the size cap.
The output is written atomically (temp file inside the output
directory, mode 0644 set before an os.replace rename), so a reader
never sees a partial entry and the grader can always read the file.
Standard library only; no external binaries, no network.
"""

import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ART_PATH = os.path.join(HERE, "art.jpg")
OUTPUT_PATH = "/output/entry.png"

MAX_BYTES = 1_048_576  # 1 MiB gate cap
EXPECTED_WIDTH = 1024
EXPECTED_HEIGHT = 1024
OUTPUT_MODE = 0o644

# JPEG Start Of Frame markers that carry dimensions (baseline/extended/
# progressive). Excludes DHT (0xC4), JPG (0xC8) and DAC (0xCC).
SOF_MARKERS = {0xC0, 0xC1, 0xC2}
# Markers with no length field: SOI, EOI, TEM and RST0-RST7.
STANDALONE_MARKERS = {0xD8, 0xD9, 0x01} | set(range(0xD0, 0xD8))


def jpeg_dimensions(data: bytes) -> tuple[int, int]:
    """Return (width, height) parsed from the JPEG SOF segment."""
    if len(data) < 4 or data[0] != 0xFF or data[1] != 0xD8:
        raise ValueError("artwork is not a JPEG (missing FF D8 start marker)")

    pos = 2
    while pos < len(data) - 1:
        if data[pos] != 0xFF:
            raise ValueError(f"corrupt JPEG: expected marker at byte {pos}")
        # Skip 0xFF fill bytes before the marker code.
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            break
        marker = data[pos]
        pos += 1

        if marker in STANDALONE_MARKERS:
            continue
        if marker == 0xDA:  # Start Of Scan: image data begins, no SOF seen.
            break
        if pos + 2 > len(data):
            raise ValueError("truncated JPEG: segment length missing")
        (segment_length,) = struct.unpack_from(">H", data, pos)
        if segment_length < 2 or pos + segment_length > len(data):
            raise ValueError("truncated JPEG: segment overruns file")

        if marker in SOF_MARKERS:
            if segment_length < 7:
                raise ValueError("corrupt JPEG: SOF segment too short")
            # Layout: length(2), precision(1), height(2), width(2).
            height, width = struct.unpack_from(">HH", data, pos + 3)
            return width, height

        pos += segment_length

    raise ValueError("corrupt JPEG: no SOF segment found")


def validate_artwork(data: bytes) -> None:
    """Raise ValueError unless data passes the image gate."""
    if not data:
        raise ValueError("artwork file is empty")
    if len(data) > MAX_BYTES:
        raise ValueError(
            f"artwork is {len(data)} bytes, over the {MAX_BYTES}-byte gate cap"
        )
    if data[-2:] != b"\xff\xd9":
        raise ValueError("artwork is not a whole JPEG (missing FF D9 end marker)")
    width, height = jpeg_dimensions(data)
    if (width, height) != (EXPECTED_WIDTH, EXPECTED_HEIGHT):
        raise ValueError(
            f"artwork is {width}x{height}, gate requires "
            f"{EXPECTED_WIDTH}x{EXPECTED_HEIGHT}"
        )


def write_output(data: bytes) -> None:
    """Atomically write data to OUTPUT_PATH with mode 0644.

    Writes a temp file inside the output directory (creating that
    directory if needed, but never chmod-ing it: in the grader it is a
    root-owned mount point), sets 0644 on the temp file, then renames
    over the destination. The temp file is removed on any failure.
    """
    output_dir = os.path.dirname(OUTPUT_PATH)
    os.makedirs(output_dir, exist_ok=True)

    fd, temp_path = tempfile.mkstemp(
        dir=output_dir, prefix=".entry-", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        # mkstemp creates 0600; the grader reads as another user.
        os.chmod(temp_path, OUTPUT_MODE)
        os.replace(temp_path, OUTPUT_PATH)
    except BaseException:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise

    written = os.path.getsize(OUTPUT_PATH)
    if written != len(data) or written > MAX_BYTES:
        raise OSError(
            f"output size guard failed: wrote {written} bytes, "
            f"expected {len(data)} (cap {MAX_BYTES})"
        )


def main() -> int:
    try:
        with open(ART_PATH, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        print(f"error: cannot read artwork {ART_PATH}: {exc}", file=sys.stderr)
        return 1

    try:
        validate_artwork(data)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    try:
        write_output(data)
    except OSError as exc:
        print(f"error: cannot write {OUTPUT_PATH}: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
