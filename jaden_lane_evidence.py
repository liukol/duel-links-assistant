"""Positive evidence for a *vacant* Duel Links zone, not for a legal action.

The fixed perspective belongs to the UI, not the mat. Each entry is the
cap pair and the two endpoints of each sloping rail (9px in from the
caps). Logical x is the same one used by the stats/slot readers. A False
result includes occupied, covered, unexpected shape and indeterminate.
"""
import numpy as np


# (logical x, row) -> (top, bottom, upper left, lower left, upper right, lower right)
_LAYOUT = {
    (719, 243): (243, 321, 692, 689, 749, 747),
    (813, 243): (243, 321, 785, 784, 841, 842),
    (906, 243): (243, 321, 878, 879, 934, 937),
    (714, 334): (335, 417, 688, 685, 746, 745),
    (813, 334): (335, 417, 784, 783, 842, 843),
    (912, 334): (335, 417, 880, 881, 938, 941),
    (714, 424): (424, 513, 684, 681, 744, 743),
    (912, 424): (424, 513, 882, 883, 942, 945),
    (714, 521): (520, 614, 680, 676, 742, 740),
    (813, 521): (520, 614, 782, 781, 844, 845),
    (912, 521): (520, 614, 884, 886, 946, 950),
    (704, 635): (631, 733, 675, 671, 739, 737),
    (813, 635): (631, 733, 780, 780, 845, 846),
    (922, 635): (631, 733, 886, 888, 951, 955),
}


def _phase_bands(tile):
    # A bright main-phase sweep can cross the middle of the *shared* rails.
    # Verify all three bands, across each quarter including off-card margins.
    # A single bright line, faded artwork or white rectangle is not a sweep.
    ref = tile[14:20, 4:84].mean(0)
    for start, end in ((23, 35), (48, 59), (61, 75)):
        delta = tile[start:end, 4:84] - ref
        light = (delta[:, :, 2] > 35) & (delta[:, :, 1] > 24)
        if light.any(0).reshape(4, 20).mean(1).min() < .85:
            return False
    return True


def _unobstructed(core):
    # Test darkness of a card back separately from hue; the courtyard is
    # amber. Also veto speech, a censored/flat centre and dense printed art.
    peak = core.max(2)
    dark = (peak < 55).mean()
    r, g, b = core.transpose(2, 0, 1)
    amber = ((r > g+24) & (g > b+5)).mean()
    if (dark > .50 or (peak < 28).mean() > .065 or (dark > .10 and amber > .04)
            or (core.min(2) > 231).mean() > .10):
        return False
    dx = np.abs(np.diff(core, axis=1)).max(2)
    return (dx > 72).mean() < .10 and (dx == 0).mean() < .40


def empty_at(frame, x, top):
    """Both perimeter and interior must agree; never infer from missing OCR."""
    pose = _LAYOUT.get((x, top))
    if (pose is None or getattr(frame, 'mode', None) != 'RGB'
            or frame.size != (1626, 971)):
        return False
    high, low, l0, l1, r0, r1 = pose
    tile = np.asarray(frame.crop((x-44, high-4, x+44, low+5)), dtype=np.int16)
    h = len(tile)
    # Only the UI ink itself is neutral. Saturated or busy scenery inside
    # and outside is immaterial. Require a real ridge across the label-free
    # cap; neighboring monster numbers can cover the *other* cap.
    cap = h-5 if top == 635 else 4
    cols = slice(23, 65)
    strip = tile[cap-1:cap+2, cols]
    light = np.abs(strip - (156, 158, 165)).max(2) <= 17
    light |= np.abs(strip - (190, 193, 195)).max(2) <= 15
    jump = (np.abs(strip - tile[cap-3:cap, cols]).max(2)
            + np.abs(strip - tile[cap+1:cap+4, cols]).max(2))
    cap_score = (light & (jump >= 12)).mean(1).max()
    if cap_score < .80:
        return False

    rows = np.arange(13, h-13)[:, None, None]
    rails = np.linspace((l0, r0), (l1, r1), len(rows)).round().astype(np.intp)
    ix = rails[:, :, None] + (44-x) + (-1, 0, 1)
    stroke = tile[rows, ix]
    ink = np.abs(stroke - (156, 158, 165)).max(3) <= 17
    edge = (np.abs(stroke - tile[rows, ix-3]).max(3)
            + np.abs(stroke - tile[rows, ix+3]).max(3))
    present = (ink & (edge >= 12)).any(2)
    if top == 424:
        # The phase bands may cross only the middle. Demand all four
        # exposed corners, even when a brightly lit card would be plausible.
        both = min(present[:8].mean(0).min(), present[-8:].mean(0).min())
        coverage = present.mean(0).min()
        if (both < .875 or cap_score < .94 or coverage < .30
                or (coverage < .60 and not _phase_bands(tile))):
            return False
    elif (present.mean(0).min() < .78 or present[:18].mean(0).min() < .66
          or present[-18:].mean(0).min() < .66):
        return False
    return bool(_unobstructed(tile[22:h-22, cols]))
