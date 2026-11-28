"""Read raid entrances from OCR geometry, independently of decorations."""
from dataclasses import dataclass
import re
import numpy as np


@dataclass(frozen=True)
class BossEntrance:
    route: str
    point: tuple[float, float]
    panel: tuple[float, float, float, float]


def visible_rows(boxes, size):
    width, height = size
    rows = []
    for points, label, confidence in boxes or []:
        if confidence < .65:
            continue
        x, y = np.asarray(points).mean(axis=0) / [width, height]
        if .34 <= x <= .66 and .16 <= y <= .94:
            label = ''.join(str(label).split())
            label = re.sub(r'^(特殊救援决斗|救援决斗)[:：]?\d{1,2}[:：]\d{2}$', r'\1', label)
            rows.append((label, float(x), float(y)))
    return sorted(set(rows), key=lambda row: row[2])


def entrances(boxes, size, special_section=False):
    rows = visible_rows(boxes, size)
    headings = [(label, y) for label, x, y in rows
                if label in ('特殊救援', '普通救援', '救援')]
    buttons = [(label, x, y) for label, x, y in rows
               if label in ('决斗', '救援决斗', '特殊救援', '特殊救援决斗')
               and .40 <= x <= .59 and y < .935]
    found = []
    for label, x, y in buttons:
        above = [heading for heading in headings if heading[1] < y]
        section = above[-1][0] if above else ('特殊救援' if special_section else '')
        if label == '特殊救援' and (label, y) in headings:
            # A section title is not a button.
            continue
        route = 'special' if label == '特殊救援决斗' or section == '特殊救援' else 'normal'
        if label == '决斗':
            # Other players use 挑战决斗; never infer an own boss from an
            # isolated 决斗 or from the separate 毕业表演决斗 button.
            nearby = ''.join(t for t, _, ry in rows if y - .24 < ry < y)
            graduation = any(t == '毕业表演决斗' and 0 < ry-y < .13 for t, _, ry in rows)
            if section or not graduation or 'LP' not in nearby.upper() or 'LVL' not in nearby.upper():
                continue
            if re.search(r'LP[:：]?0/', nearby.upper()):
                continue
            route = 'own'
        other_y = [by for _, _, by in buttons if abs(by-y) > .012]
        top = max(.16, y-.045, max((by+y)/2 for by in other_y if by < y) if any(by < y for by in other_y) else .16)
        bottom = min(.94, y+.045, min((by+y)/2 for by in other_y if by > y) if any(by > y for by in other_y) else .94)
        candidate = BossEntrance(route, (x, y), (.345, top, .657, bottom))
        if not any(entry.route == route and abs(entry.point[1]-y) < .012 for entry in found):
            found.append(candidate)
    return sorted(found, key=lambda entry: (('own', 'special', 'normal').index(entry.route), entry.point[1]))


def rescue_seconds(text):
    # Only a two-part countdown belongs to a rescue entrance. Own boss lifetime
    # and other players' HH:MM:SS must not become a rescue cooldown.
    match = re.search(r'(?<![\d:：])(\d{1,2})[:：](\d{2})(?![\d:：])', ''.join(text.split()))
    return int(match[1])*60+int(match[2]) if match and int(match[2]) < 60 else 0


def scan_signature(boxes, size):
    return tuple((label, round(y, 2)) for label, x, y in visible_rows(boxes, size)
                 if label in ('决斗', '毕业表演决斗', '救援决斗', '特殊救援决斗',
                              '特殊救援', '普通救援', '救援', '让它立刻出现'))
