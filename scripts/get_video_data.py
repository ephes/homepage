"""Print oriented video frame dimensions or square-pixel display dimensions.

Usage::

    uv run python scripts/get_video_data.py [--display-size] <local path or URL>

The argument is handed to ffprobe as the value of ``-i`` in an argument list,
never through a shell: quotes, spaces, ``$(...)`` or backticks in it are plain
text, and a value that starts with ``-`` is still the input, not an option
(ffprobe has no ``--`` separator, the ``-i`` option is its boundary).

The first video stream excluding attached pictures, thumbnails and cover art
is probed for frame dimensions, sample aspect ratio and rotation metadata as JSON. The input
itself is never printed and ffprobe's messages, which
repeat it, are discarded: a signed URL (query string with credentials) does
not end up in terminal scrollback or logs. ffprobe gets 60 seconds and a 64 KiB
JSON report limit. A timeout or oversized report ends with an error.
"""

import json
import math
import os
import re
import selectors
import subprocess
import sys
import time

FFPROBE_TIMEOUT_SECONDS = 60
FFPROBE_REPORT_LIMIT = 64 * 1024


class VideoProbeError(Exception):
    """ffprobe could not be run or reported no video stream with a size."""


def ffprobe_command(source: str) -> list[str]:
    """Return the ffprobe argument list; ``source`` is one unchanged argument after ``-i``."""
    return [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "V:0",
        "-show_entries",
        "stream=width,height,sample_aspect_ratio:stream_side_data=rotation:stream_tags=rotate",
        "-of",
        "json",
        "-i",
        source,
    ]


def rotation_degrees(value: object) -> float | None:
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        try:
            angle = float(value)
        except (ValueError, OverflowError):
            return None
        if math.isfinite(angle):
            return angle
    return None


def stream_rotation(stream: dict) -> float:
    side_data = stream.get("side_data_list")
    if isinstance(side_data, list):
        for entry in side_data:
            if isinstance(entry, dict) and (angle := rotation_degrees(entry.get("rotation"))) is not None:
                return angle

    tags = stream.get("tags")
    if isinstance(tags, dict):
        return rotation_degrees(tags.get("rotate")) or 0.0
    return 0.0


def display_width(width: int, sample_aspect_ratio: object) -> int:
    """Scale to square pixels, rounding half up and keeping at least one pixel."""
    if not isinstance(sample_aspect_ratio, str):
        return width
    # ffprobe writes the two integer components of an AVRational (signed 32-bit).
    ratio = re.fullmatch(r"([0-9]{1,10}):([0-9]{1,10})", sample_aspect_ratio)
    if ratio is None:
        return width
    numerator, denominator = map(int, ratio.groups())
    if not numerator or not denominator:
        return width
    return max(1, (width * numerator + denominator // 2) // denominator)


def parse_dimensions(output: bytes | str, *, display_size: bool = False) -> tuple[int, int] | None:
    """Return the requested dimensions in presentation orientation, or None."""
    try:
        streams = json.loads(output)["streams"]
        stream = streams[0]
        width, height = stream["width"], stream["height"]
    except (ValueError, LookupError, TypeError):
        return None
    if not all(isinstance(value, int) and not isinstance(value, bool) and value > 0 for value in (width, height)):
        return None
    if display_size:
        width = display_width(width, stream.get("sample_aspect_ratio"))
    if stream_rotation(stream) % 180 == 90:
        width, height = height, width
    return width, height


def remaining_time(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


def read_probe_report(fd: int, deadline: float) -> bytes:
    report = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(fd, selectors.EVENT_READ)
        while selector.select(remaining_time(deadline)):
            remaining_time(deadline)
            chunk = os.read(fd, min(16 * 1024, FFPROBE_REPORT_LIMIT + 1 - len(report)))
            remaining_time(deadline)
            if not chunk:
                return bytes(report)
            report.extend(chunk)
            if len(report) > FFPROBE_REPORT_LIMIT:
                raise VideoProbeError(f"ffprobe JSON report exceeded {FFPROBE_REPORT_LIMIT} bytes")
    raise TimeoutError


def probe(source: str, timeout: float = FFPROBE_TIMEOUT_SECONDS, *, display_size: bool = False) -> tuple[int, int]:
    if not source or "\x00" in source:
        raise VideoProbeError("the input must be a non-empty path or URL")
    try:
        process = subprocess.Popen(
            ffprobe_command(source),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError as error:
        raise VideoProbeError(f"ffprobe could not be started ({error.strerror or type(error).__name__})") from None
    deadline = time.monotonic() + timeout
    try:
        with process:
            try:
                assert process.stdout is not None
                report = read_probe_report(process.stdout.fileno(), deadline)
                returncode = process.wait(timeout=remaining_time(deadline))
                remaining_time(deadline)
            finally:
                if process.returncode is None:
                    process.kill()
                    process.wait()
    except (TimeoutError, subprocess.TimeoutExpired):
        raise VideoProbeError(f"ffprobe did not finish within {timeout:g} seconds") from None
    except OSError:
        raise VideoProbeError("ffprobe could not finish reading the JSON report") from None
    # ffprobe's messages repeat the input, so they are discarded and never shown.
    if returncode != 0:
        raise VideoProbeError(f"ffprobe failed with exit status {returncode}")
    dimensions = parse_dimensions(report, display_size=display_size)
    if dimensions is None:
        raise VideoProbeError("ffprobe reported no video stream with a size for the input")
    return dimensions


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    display_size = args[:1] == ["--display-size"]
    if display_size:
        args = args[1:]
    if len(args) != 1:
        print("usage: get_video_data.py [--display-size] <local path or URL>", file=sys.stderr)
        return 2
    try:
        width, height = probe(args[0], display_size=display_size)
    except VideoProbeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(width, height)
    return 0


if __name__ == "__main__":
    sys.exit(main())
