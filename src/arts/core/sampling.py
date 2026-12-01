import math
from fractions import Fraction

from arts.core.project import MAX_FRAMES


def sample_frames(start, end, source_fps, target_fps):
    if type(start) not in (float, int) or type(end) not in (float, int):
        raise ValueError("Use numeric frame endpoints.")
    if not all(math.isfinite(x) for x in (start, end)) or end < start:
        raise ValueError("The animation range is invalid.")
    if type(source_fps) is not int or type(target_fps) is not int or min(source_fps, target_fps) < 1:
        raise ValueError("Both frame rates must be positive integers.")
    first = Fraction(str(start))
    last = Fraction(str(end))
    step = Fraction(source_fps, target_fps)
    count = int((last - first) // step) + 1
    if count > MAX_FRAMES:
        raise ValueError(f"Reduce the range or frame rate to at most {MAX_FRAMES:,} samples.")
    return [float(first + i * step) for i in range(count)]
