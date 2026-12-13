"""Image-based targets for movable world portraits and duel controls."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


@dataclass(frozen=True)
class Target:
    position: tuple[float, float]
    score: float
    name: str


def crop(image: Image.Image, roi: list[float]) -> Image.Image:
    width, height = image.size
    return image.crop(tuple(round(value * size) for value, size in zip(roi, (width, height, width, height))))


class PortraitFinder:
    def __init__(self, root: Path):
        self.root = root
        self.cache: dict[str, Image.Image] = {}

    def home_targets(self, image, settings, reader):
        """Read only the right-hand HOME rail. EVENT is above its portrait."""
        targets = self.find(image, settings)
        rail = crop(image, [.654, .376, .71, .752])
        labels = reader.boxes(rail.resize((rail.width*2, rail.height*2)))
        kinds = {'标准':'standard', '传奇':'legendary', '其他':'vagabond',
                 '无名':'vagabond', 'EVENT':'event'}
        for points, text, confidence in labels:
            label = ''.join(str(text).split()).upper()
            if label not in kinds or confidence < (.87 if label == 'EVENT' else .68):
                continue
            x,y = np.mean(points,axis=0)/2
            x = (round(image.width*.654)+x)/image.width
            y = (round(image.height*.376)+y)/image.height
            if not .668 < x < .7:
                continue
            if label == 'EVENT':
                if not .44 < y < .713:
                    continue
                y += .039
            else:
                y -= .035
            targets = [t for t in targets if abs(t.position[1]-y) > .043]
            targets.append(Target((float(x),float(y)),float(confidence),kinds[label]))
        return sorted(targets,key=lambda t:t.position[1])

    def find(self, image: Image.Image, config: dict) -> list[Target]:
        search_roi = config["search_roi"]
        scene = np.asarray(crop(image.convert("RGB"), search_roi))
        gray = cv2.cvtColor(scene, cv2.COLOR_RGB2GRAY)
        width, height = image.size
        found = []
        for spec in config.get("targets", []):
            reference = spec["reference"]
            if reference not in self.cache:
                with Image.open(self.root / reference) as source:
                    self.cache[reference] = source.convert("RGB")
            template = np.asarray(crop(self.cache[reference], spec["roi"]))
            reference_width = self.cache[reference].width
            scale = width / reference_width
            if scale != 1:
                template = cv2.resize(template, None, fx=scale, fy=scale)
            tw, th = template.shape[1], template.shape[0]
            if tw > scene.shape[1] or th > scene.shape[0]:
                continue
            needle = cv2.cvtColor(template, cv2.COLOR_RGB2GRAY)
            if needle.std() < 5:
                continue
            scores = cv2.matchTemplate(gray, needle, cv2.TM_CCOEFF_NORMED)
            for _ in range(int(config.get("max_candidates", 16))):
                _, maximum, _, location = cv2.minMaxLoc(scores)
                if maximum < float(spec.get("threshold", 0.88)):
                    break
                x, y = location
                absolute_x = round(search_roi[0] * width) + x + tw / 2
                absolute_y = round(search_roi[1] * height) + y + th / 2
                position = (absolute_x / width, absolute_y / height)
                if 0 <= position[0] <= 1 and 0 <= position[1] <= 1:
                    found.append(Target(position, maximum, spec["name"]))
                scores[max(0, y - th // 2):y + th // 2 + 1, max(0, x - tw // 2):x + tw // 2 + 1] = -1
        if config.get("detect_portrait_rings"):
            hsv = cv2.cvtColor(scene, cv2.COLOR_RGB2HSV)
            cyan = cv2.inRange(hsv, np.array([75, 100, 140]), np.array([105, 255, 255]))
            scale = width / int(config.get("reference_width", 1626))
            circles = cv2.HoughCircles(cyan, cv2.HOUGH_GRADIENT, 1, max(1, round(35 * scale)),
                                       param1=80, param2=15, minRadius=max(1, round(20 * scale)),
                                       maxRadius=max(2, round(32 * scale)))
            if circles is not None:
                skin_mask = cv2.inRange(cv2.cvtColor(scene, cv2.COLOR_RGB2YCrCb),
                                        np.array([0, 133, 77]), np.array([255, 173, 127]))
                yy, xx = np.indices(cyan.shape)
                for x, y, radius in circles[0]:
                    interior = (xx - x) ** 2 + (yy - y) ** 2 < (radius * 0.65) ** 2
                    if not interior.any():
                        continue
                    skin = float(np.mean(skin_mask[interior] > 0))
                    gold = float(np.mean(((hsv[:, :, 0] >= 15) & (hsv[:, :, 0] <= 40) & (hsv[:, :, 1] > 90))[interior]))
                    if skin < float(config.get("min_face_fraction", 0.12)) or gold > 0.50:
                        continue
                    if float(scene[interior].std()) < 30:
                        continue
                    position = ((round(search_roi[0] * width) + float(x)) / width,
                                (round(search_roi[1] * height) + float(y)) / height)
                    if 0 <= position[0] <= 1 and 0 <= position[1] <= 1:
                        found.append(Target(position, 0.80 + min(skin, 0.19), "圆形普通路人头像"))
        merged = []
        for target in sorted(found, key=lambda item: item.score, reverse=True):
            if any(np.hypot((target.position[0] - old.position[0]) * width,
                            (target.position[1] - old.position[1]) * height) < 30 for old in merged):
                continue
            merged.append(target)
        return sorted(merged, key=lambda item: (item.position[1], item.position[0]))


def text_target(boxes: list, words: list[str], roi: list[float], size: tuple[int, int], min_confidence: float = .8) -> tuple[float, float] | None:
    width, height = size
    matches = []
    for box, text, confidence in boxes:
        if float(confidence) < min_confidence:
            continue
        compact = "".join(str(text).split())
        if not any(word == compact for word in words):
            continue
        points = np.asarray(box)
        x, y = points.mean(axis=0) / np.asarray(size)
        if roi[0] <= x <= roi[2] and roi[1] <= y <= roi[3]:
            matches.append((float(x), float(y)))
    return matches[0] if len(matches) == 1 else None


class GateMenuFinder:
    """Locate the permanent classic logo and the dashed rows above/below it."""
    def __init__(self, root: Path):
        self.root = root
        self.template = None
        self.world_templates = {}

    def rows(self, image, settings):
        roi = settings["search_roi"]
        scene = np.asarray(crop(image.convert("RGB"), roi))
        hsv = cv2.cvtColor(scene, cv2.COLOR_RGB2HSV)
        lines = (hsv[:, :, 1] < 55) & (hsv[:, :, 2] > 65) & (hsv[:, :, 2] < 210)
        counts = lines[:, 8:-8].mean(axis=1)
        candidates = np.flatnonzero(counts > .32)
        groups = []
        for y in candidates:
            if not groups or y - groups[-1][-1] > 4:
                groups.append([int(y)])
            else:
                groups[-1].append(int(y))
        return [(roi[1] * image.height + np.mean(g))/image.height for g in groups if len(g) <= 3
                and np.mean(counts[g]) > .48]

    def is_menu(self, image, settings):
        rows = self.rows(image, settings)
        if len(rows) < 3:
            return False
        gaps = np.diff(rows)
        return bool(np.max(gaps)-np.min(gaps) < .01 and .045 < np.mean(gaps) < .12)

    def locate(self, image, settings):
        roi = settings["search_roi"]
        rows = self.rows(image, settings)
        if len(rows) < 3:
            return None, rows
        if self.template is None:
            with Image.open(self.root / settings["reference"]) as source:
                self.template = np.asarray(source.convert("RGB"))
        scene = cv2.cvtColor(np.asarray(crop(image.convert("RGB"), roi)), cv2.COLOR_RGB2GRAY)
        best = None
        # Desired logo width is proportional to the central game viewport.
        for fraction in np.linspace(.07, .17, 31):
            width = round(image.width * fraction)
            height = round(self.template.shape[0] * width / self.template.shape[1])
            if height >= scene.shape[0] or width >= scene.shape[1]:
                continue
            needle = cv2.cvtColor(cv2.resize(self.template, (width,height)), cv2.COLOR_RGB2GRAY)
            _, score, _, point = cv2.minMaxLoc(cv2.matchTemplate(scene, needle, cv2.TM_CCOEFF_NORMED))
            if best is None or score > best[0]:
                best = (score, (roi[0] + (point[0]+width/2)/image.width,
                                roi[1] + (point[1]+height/2)/image.height))
        return (best[1] if best and best[0] >= settings.get("threshold", .70) else None), rows

    def world_position(self, image, settings, world, ocr):
        from character_names import GATE_WORLDS, normalized

        if world == "DM":
            return self.locate(image, settings)[0]
        roi = settings["search_roi"]
        region = crop(image, roi)
        words = {normalized(word) for word in GATE_WORLDS[world][1]}
        rows = self.rows(image, settings)
        if len(rows) < 2:
            return None
        gap = float(np.median(np.diff(rows)))
        edges = [rows[0] - gap, *rows, rows[-1] + gap]

        def row_center(relative_y):
            y = (round(roi[1] * image.height) + relative_y) / image.height
            for top, bottom in zip(edges, edges[1:]):
                center = (top + bottom) / 2
                if top < y < bottom and roi[1] + gap/4 < center < roi[3] - gap/4:
                    return center
            return None

        logo_y = self.world_logo_y(region, image.width, world)
        if logo_y is not None:
            center = row_center(logo_y)
            if center is not None:
                return (roi[0] + .12, center)

        matches = set()
        for box, label, confidence in ocr.boxes(region):
            key = normalized(label)
            if confidence < .75 or not (key in words or any(key == prefix + word
                    for prefix in ("yugioh", "遊戯王", "游戏王", "遊戲王") for word in words)):
                continue
            center = row_center(np.asarray(box).mean(axis=0)[1])
            if center is not None:
                matches.add((roi[0] + .12, center))
        return matches.pop() if len(matches) == 1 else None

    def world_logo_y(self, region, image_width, world):
        if world not in self.world_templates:
            name = "vrains" if world == "V6" else world.lower()
            path = self.root / "assets" / f"gate_world_{name}.png"
            self.world_templates[world] = None
            if path.is_file():
                with Image.open(path) as source:
                    self.world_templates[world] = np.asarray(source.convert("L"))
        template = self.world_templates[world]
        if template is None:
            return None
        scene = np.asarray(region.convert("L"))
        best_score, best_y = .86, None
        for factor in (.92, .96, 1., 1.04, 1.08):
            scale = factor * image_width / 1624
            width = round(template.shape[1] * scale)
            height = round(template.shape[0] * scale)
            if not (0 < width <= scene.shape[1] and 0 < height <= scene.shape[0]):
                continue
            needle = cv2.resize(template, (width,height))
            _, score, _, (_,y) = cv2.minMaxLoc(cv2.matchTemplate(scene, needle, cv2.TM_CCOEFF_NORMED))
            if score > best_score:
                best_score, best_y = score, y + height/2
        return best_y

    def selection(self, image, settings, kind):
        anchor, rows = self.locate(image, settings)
        if anchor is None:
            return "scroll", None
        if kind == "blue":
            return "select", anchor
        above = [y for y in rows if y < anchor[1]]
        if len(above) == 1 and len(rows) >= 3:
            previous = above[0] - float(np.median(np.diff(rows)))
            # The panel has a blank header before its first dashed row.
            # A synthetic row is valid only inside the actual row area.
            if previous >= settings["search_roi"][1] - .012 and (previous+above[0])/2 >= .60:
                above.insert(0, previous)
        if len(above) >= 2:
            return "select", (anchor[0], (above[-1]+above[-2])/2)
        # At the first row, reveal the possible activity row above it first.
        if len(above) == 1 or anchor[1] - settings["search_roi"][1] < .12:
            return "top", None
        return "scroll", None
