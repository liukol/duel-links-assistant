"""Conservative OCR name verification using a locally cached source catalog."""
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path


GATE_WORLDS = {
    'DM': ('DM · 决斗怪兽', ('DM',)),
    'DSOD': ('DSOD · 次元的黑暗面', ('DSOD', 'THE DARK SIDE OF DIMENSIONS', 'DARK SIDE OF DIMENSIONS', '次元的黑暗面')),
    'GX': ('GX · 决斗学院', ('GX', 'デュエルモンスターズGX', '决斗怪兽GX')),
    '5DS': ('5D’s · 同调世界', ("5D's", 'ファイブディーズ')),
    'Z4': ('ZEXAL · 超量世界', ('ZEXAL', 'ゼアル')),
    'A5': ('ARC-V · 灵摆世界', ('ARC-V', 'アークファイブ')),
    'V6': ('VRAINS · 连接世界', ('VRAINS', 'ヴレインズ')),
    'S7': ('SEVENS · 超速决斗', ('SEVENS', 'セブンス')),
    'G8': ('GO RUSH!! · 超速决斗', ('GO RUSH', 'ゴーラッシュ')),
}


def gate_characters(world):
    return tuple(dict.fromkeys(row['name'] for row in catalog() if world in row['worlds']))


@lru_cache(maxsize=1)
def game_names():
    return {(world,row['name']): label for row in catalog()
            for world,label in [(None,row.get('game_name')), *row.get('game_names', {}).items()] if label}


def game_display_name(name, world=None):
    names = game_names()
    return names.get((world,name), names.get((None,name),name))


def normalized(value):
    value = unicodedata.normalize('NFKC', str(value))
    return re.sub(r'[^\w\u4e00-\u9fff]', '', value).casefold()


@lru_cache(maxsize=1)
def catalog():
    path = Path(__file__).resolve().parent/'assets/character_names.json'
    try:
        return json.loads(path.read_text(encoding='utf-8'))['characters']
    except (OSError, ValueError, KeyError):
        return []


@lru_cache(maxsize=1)
def name_index():
    index = {}
    for row in catalog():
        for name in (row['name'], row.get('game_name', row['name']), *row.get('aliases', [])):
            key = normalized(name)
            for world in (None, *row['worlds']):
                index.setdefault((world, key), set()).add(row['name'])
        for world,name in row.get('game_names', {}).items():
            for scope in (world,None):
                index.setdefault((scope, normalized(name)),set()).add(row['name'])
    return index


def verify_character_name(raw, world=None):
    # Exact reviewed aliases only; ambiguous names and wrong worlds stay unknown.
    matches = name_index().get((world, normalized(raw)), set())
    return next(iter(matches)) if len(matches) == 1 else None
