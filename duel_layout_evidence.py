"""Evidence for screen layout, deliberately separate from action approval."""
import numpy as np


def opaque_picker_rails(frame):
    """Two opaque horizontal dividers of the lower picker.

    The background is visible *between* the dividers. Do not test the
    average color there as an identity, slot highlight, or enabled button.
    """
    return _picker_rails(frame, 538, 1, 566)


def wrapped_picker_rails(frame):
    """Two-line response question, not the ordinary one-line picker.

    Layout evidence only. It says nothing about the response, which card
    belongs to whom, or whether the activation button is enabled.
    """
    return _picker_rails(frame, 527, 2, 574)


def _picker_rails(frame, top, height, bottom):
    if frame is None or frame.mode != 'RGB' or frame.size != (1626, 971):
        return False
    window = np.asarray(frame.crop((500, top-7, 1140, bottom+12)), dtype=np.int16)
    for y, h, minimum in ((7, height, 145), (bottom-top+7, 5, 57)):
        pixels = window[y:y + h]
        # Require near-continuity across the rail, not a patch at one end.
        projected = pixels[:, :, 2] - pixels[:, :, 0] > minimum
        if projected.mean() < .94 or any(piece.mean() < .88 for piece in np.array_split(projected, 4, axis=1)):
            return False
        # A blue floor can satisfy both colors without drawing a border.
        # Each quarter needs a real edge relative to neighboring rows.
        jump = np.maximum(*(np.abs(pixels - window[y+d:y+d+h]).mean((0,2)) for d in (-7,7)))
        if any((piece>8).mean()<.85 for piece in np.array_split(jump,4)):
            return False
    return True


def picker_rails(frame):
    """Known single/wrapped layouts; does not identify a selectable action."""
    return opaque_picker_rails(frame) or wrapped_picker_rails(frame)
