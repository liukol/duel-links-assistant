from __future__ import annotations

from window_layout import (DEFAULT_LAYOUT, enable_dpi_awareness, validate_layout,
                           map_point, prepare_game_window, validate_client_size)
import ctypes
import ctypes.wintypes
import copy
from contextlib import contextmanager
import json
import logging
import hashlib
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import cv2
from PIL import Image
from game_vision import PortraitFinder, GateMenuFinder, crop, text_target
from duel_policy import DuelFrame, SimpleEquipPolicy, selected_card
from click_duel import ClickDuelPolicy
from pve_memory import PveWinSession, UnsupportedEngineVersion
from character_roster import roster_entries
from character_names import verify_character_name
from level_rewards import target_reached, validate_rules
from training_schedule import cleanup_due, gate_wait_until
from event_boss import entrances as boss_entrances, rescue_seconds, scan_signature, visible_rows
import win32con
import win32gui
import win32ui

try:
    from rapidocr_onnxruntime import RapidOCR
except Exception:  # pragma: no cover
    RapidOCR = None


ROOT = Path(__file__).resolve().parent
LOGGER = logging.getLogger("duel_assist")


@contextmanager
def live_session_lock(path: Path):
    """Prevent the GUI and CLI from issuing inputs concurrently."""
    import msvcrt
    with path.open("a+b") as handle:
        if handle.seek(0, 2) == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("已有 DL 脚本正在运行，请先停止那个实例") from exc
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


GATE_LEVELS = (10, 20, 30, 40)


class ScreenState(str, Enum):
    EXIT_CONFIRM = "exit_confirm"
    NETWORK_RETRY = "network_retry"
    HOME = "home"
    GATE_LIST = "gate_list"
    GATE_SWITCH = "gate_switch"
    GATE_DETAIL = "gate_detail"
    CHARACTER_SELECT = "character_select"
    CHARACTER_PAGE = "character_page"
    DIALOG = "dialog"
    RESULT = "result"
    LEVEL_REWARD = "level_reward"
    LEVEL_UP_NOTICE = "level_up_notice"
    REWARD_ANIMATION = "reward_animation"
    ACTIVITY_REWARD = "activity_reward"
    ITEM_REWARD = "item_reward"
    ITEM_REWARD_NEXT = "item_reward_next"
    SCORE = "score"
    DUEL_READY = "duel_ready"
    DUEL_RUNNING = "duel_running"
    RESOURCE_NOTICE = "resource_notice"
    CLEANUP_NOTICE = "cleanup_notice"
    REWARD_MULTIPLIER = "reward_multiplier"
    MAINTENANCE = "maintenance"
    ACTIVITY_NOTICE = "activity_notice"
    EVENT_BOSS = "event_boss"
    EVENT_BOSS_FINISH = "event_boss_finish"
    EVENT_BOSS_PARTICIPANTS = "event_boss_participants"
    UNKNOWN = "unknown"
    TITLE_SCREEN = "title_screen"
    LOGIN_NOTICE = "login_notice"


def classify_text(text: str) -> ScreenState:
    """Classify only pages whose visible controls have been inspected."""
    compact = "".join(text.split())
    if ('确认退出' in compact or '确认关闭该应用程序' in compact) and '取消' in compact:
        return ScreenState.EXIT_CONFIRM
    if ('重试' in compact or '重新连接' in compact) and any(word in compact for word in (
            '没发现网络连接','未发现网络连接','没有网络连接','网络连接失败','连接中断','连接错误','通信错误','通讯错误')):
        return ScreenState.NETWORK_RETRY
    if '正在维护' in compact or ('维护信息' in compact and '无法访问' in compact):
        return ScreenState.MAINTENANCE
    if '开始游戏' in compact and '数据转移' in compact and ('设置' in compact or '隐私政策' in compact):
        return ScreenState.TITLE_SCREEN
    if all(word in compact for word in ('通知', '维护/更新', '问题')):
        return ScreenState.LOGIN_NOTICE
    # Loading tips describe other screens, including shops and gates. They
    # are not navigation evidence. In an auto-duel context UNKNOWN waits.
    if re.match(r'^(?:\[提示\]|【提示】|\[TIPS\])', compact, re.I):
        return ScreenState.UNKNOWN
    if '出现信息' in compact and '前往活动页面' in compact and '关闭' in compact:
        return ScreenState.ACTIVITY_NOTICE
    if "获得活动分数" in compact:
        return ScreenState.ACTIVITY_REWARD
    if '完成救援' in compact or '完成讨伐' in compact:
        return ScreenState.EVENT_BOSS_FINISH
    if '下一步' in compact and (any(word in compact for word in ('参战者', '救援其他决斗者')) or
                              ('详情' in compact and '毕业表演决斗' in compact)):
        return ScreenState.EVENT_BOSS_PARTICIPANTS
    if len(re.findall(r'奖励倍率[:：]?[123]倍', compact)) >= 2:
        return ScreenState.REWARD_MULTIPLIER
    if "决斗珠" in compact and "无名训练师" in compact and "前往商店" in compact:
        return ScreenState.CLEANUP_NOTICE
    if any(word in compact for word in ("没有标准决斗者", "没有可挑战的决斗者", "标准决斗者已耗尽")):
        return ScreenState.CLEANUP_NOTICE
    if "获得活动物品" in compact or ("已领取物品" in compact and "决斗结果" in compact):
        return ScreenState.ITEM_REWARD
    if "GETITEM" in compact or ("下一步" in compact and "礼物" in compact):
        return ScreenState.ITEM_REWARD_NEXT
    if "获得活动分数" in compact:
        return ScreenState.ACTIVITY_REWARD
    if any(word in compact for word in ("钥匙不足", "物品不足", "所需物品不足", "次数已用完")):
        return ScreenState.RESOURCE_NOTICE
    if any(word in compact for word in ("关闭", "确认")) and compact.count("等级") >= 3:
        return ScreenState.CHARACTER_SELECT
    if "技能列表" in compact and "更换系列" in compact:
        return ScreenState.CHARACTER_PAGE
    if "更换系列" in compact and "等级" in compact:
        return ScreenState.CHARACTER_PAGE
    if any(word in compact for word in ('你赢了', '你输了', '你赢子', '你输子')) or ('平局' in compact and ('平局结束' in compact or '决斗结束' in compact)):
        return ScreenState.RESULT
    if "角色升级奖励" in compact or ("角色等级" in compact and any(word in compact for word in ("决斗结果", "下一步"))):
        return ScreenState.LEVEL_REWARD
    if "决斗评价" in compact:
        return ScreenState.SCORE
    if "剧情记录" in compact:
        return ScreenState.DIALOG
    has_duel_hud = any(word in compact for word in ("自动控制", "决斗记录"))
    turn = re.search(r'回合(?:\d+)?(?:你|对手).*?(?:行动|战斗|战步|结束|抽卡|抽牌|抽取)步骤', compact)
    if ("结束回合" in compact or ("决斗记录" in compact and "LP" in compact)
            or (turn and (has_duel_hud or re.match(r"回合\d+",turn[0])))
            or ("正在自动决斗" in compact and has_duel_hud)):
        return ScreenState.DUEL_RUNNING
    if any(word in compact for word in ("选择装备对象", "选择装备目标", "选择攻击对象", "选择攻击目标")):
        return ScreenState.DUEL_RUNNING
    if "自动决斗" in compact:
        return ScreenState.DUEL_READY
    if ('救援决斗' in compact or '特殊救援' in compact or
            ('毕业表演决斗' in compact and ('活动分数' in compact or 'RAIDDUEL' in compact.upper())) or
            ('活动分数' in compact and any(word in compact for word in ('让它立刻出现', '讨伐数', '讨伐', '救援')))):
        return ScreenState.EVENT_BOSS
    if re.search(r"关卡\d+", compact) and any(word in compact.upper() for word in ("HOME", "WORLD")):
        return ScreenState.HOME
    if "传送门" in compact and ("商店" in compact or "决斗工作室" in compact):
        return ScreenState.HOME
    if "切换传送门" in compact or (
        "传送门" in compact and "活动页面" in compact
    ):
        return ScreenState.GATE_LIST
    if "切换角色" in compact or ("角色列表" in compact and "等级" in compact):
        return ScreenState.CHARACTER_SELECT
    if "决斗" in compact and "传送门" in compact:
        return ScreenState.GATE_DETAIL
    return ScreenState.UNKNOWN


_enable_dpi_awareness = enable_dpi_awareness
_enable_dpi_awareness()

def find_game_window(title_contains: str) -> int | None:
    user32 = ctypes.windll.user32
    matches: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def callback(hwnd: int, _: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        if title_contains.lower() in buffer.value.lower():
            matches.append(hwnd)
        return True

    user32.EnumWindows(callback, 0)
    return matches[0] if len(matches) == 1 else None


@dataclass
class GameWindow:
    hwnd: int
    layout: dict | None = None

    @property
    def outer_rect(self) -> tuple[int, int, int, int]:
        rect = ctypes.wintypes.RECT()
        if not ctypes.windll.user32.GetWindowRect(self.hwnd, ctypes.byref(rect)):
            raise RuntimeError("无法读取游戏窗口区域")
        return rect.left, rect.top, rect.right, rect.bottom

    @property
    def rect(self) -> tuple[int, int, int, int]:
        if not self.layout:
            return self.outer_rect
        rect = ctypes.wintypes.RECT()
        origin = ctypes.wintypes.POINT(0, 0)
        user32 = ctypes.windll.user32
        if not user32.GetClientRect(self.hwnd, ctypes.byref(rect)) or not user32.ClientToScreen(self.hwnd, ctypes.byref(origin)):
            raise RuntimeError("无法读取游戏内容区")
        return origin.x, origin.y, origin.x + rect.right, origin.y + rect.bottom

    @property
    def size(self) -> tuple[int, int]:
        left, top, right, bottom = self.rect
        return right - left, bottom - top

    def is_valid(self, title_contains: str) -> bool:
        user32 = ctypes.windll.user32
        length = user32.GetWindowTextLengthW(self.hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(self.hwnd, buffer, length + 1)
        return bool(user32.IsWindow(self.hwnd)) and title_contains.lower() in buffer.value.lower()

    def point(self, relative: Iterable[float]) -> tuple[int, int]:
        relative = tuple(float(value) for value in relative)
        if len(relative) != 2 or any(not 0 <= value <= 1 for value in relative):
            raise ValueError(f"Normalized point out of range: {relative}")
        rect = self.rect
        size = (rect[2]-rect[0], rect[3]-rect[1])
        captured = getattr(self, 'last_capture_size', None)
        if captured is not None and size != captured:
            raise RuntimeError('识别后游戏内容区尺寸变化，已取消本次操作，请重新识别')
        if self.layout:
            return map_point(relative, rect, self.layout)
        return rect[0] + round(size[0]*relative[0]), rect[1] + round(size[1]*relative[1])

    @property
    def reference_content_rect(self) -> tuple[int, int, int, int]:
        width, height = self.layout['canonical_size']
        rect = tuple(self.layout.get('reference_content_rect',
                                     [0, self.layout.get('reference_content_top', 0), width, height]))
        cl, ct, cr, cb = rect
        if not (0 <= cl < cr <= width and 0 <= ct < cb <= height):
            raise ValueError('参考游戏内容区超出参考截图范围')
        return rect


class ScreenGrabber:
    def __init__(self, game: GameWindow):
        self.game = game

    def grab(self, normalize: bool = True) -> Image.Image:
        outer = self.game.outer_rect
        client = self.game.rect
        left, top, right, bottom = outer
        width, height = right - left, bottom - top
        window_dc = win32gui.GetWindowDC(self.game.hwnd)
        source_dc = win32ui.CreateDCFromHandle(window_dc)
        memory_dc = source_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source_dc, width, height)
        memory_dc.SelectObject(bitmap)
        try:
            result = ctypes.windll.user32.PrintWindow(
                self.game.hwnd, memory_dc.GetSafeHdc(), 2
            )
            if not result:
                memory_dc.BitBlt((0, 0), (width, height), source_dc, (0, 0), win32con.SRCCOPY)
            info = bitmap.GetInfo()
            data = bitmap.GetBitmapBits(True)
            image = Image.frombuffer(
                "RGB",
                (info["bmWidth"], info["bmHeight"]),
                data,
                "raw",
                "BGRX",
                0,
                1,
            )
            if not normalize:
                return image
            if self.game.layout:
                if self.game.outer_rect != outer or self.game.rect != client:
                    raise RuntimeError('截图期间游戏窗口发生变化，请重新识别')
                image = self.normalize_window(image, outer, client)
            self.game.last_capture_size = (client[2]-client[0], client[3]-client[1])
            return image
        finally:
            win32gui.DeleteObject(bitmap.GetHandle())
            memory_dc.DeleteDC()
            source_dc.DeleteDC()
            win32gui.ReleaseDC(self.game.hwnd, window_dc)

    def normalize_window(self, image: Image.Image, outer=None, client=None) -> Image.Image:
        """Map physical client pixels into the exact client box of the reference."""
        left, top, _, _ = outer or self.game.outer_rect
        cl, ct, cr, cb = client or self.game.rect
        if not (0 <= cl-left < cr-left <= image.width and 0 <= ct-top < cb-top <= image.height):
            raise RuntimeError('游戏内容区超出截图范围，已取消识别')
        content = image.crop((cl-left, ct-top, cr-left, cb-top))
        rl, rt, rr, rb = self.game.reference_content_rect
        content = content.resize((rr-rl, rb-rt), Image.Resampling.LANCZOS)
        normalized = Image.new('RGB', tuple(self.game.layout['canonical_size']))
        normalized.paste(content, (rl, rt))
        return normalized

    def save(self, relative_path: str) -> Path:
        destination = ROOT / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        self.grab().save(destination)
        return destination

    def crop_relative(self, image: Image.Image, roi: Iterable[float]) -> Image.Image:
        """Crop a normalized [left, top, right, bottom] ROI from a window image."""
        values = tuple(float(value) for value in roi)
        if len(values) != 4 or any(value < 0 or value > 1 for value in values):
            raise ValueError(f"ROI 必须是 0 到 1 之间的四个比例值: {roi}")
        left, top, right, bottom = values
        if right <= left or bottom <= top:
            raise ValueError(f"ROI 右下角必须大于左上角: {roi}")
        width, height = image.size
        box = (
            round(width * left),
            round(height * top),
            round(width * right),
            round(height * bottom),
        )
        return image.crop(box)


class InputController:
    def __init__(self, game: GameWindow, dry_run: bool = True, background: bool = False):
        self.game = game
        self.dry_run = dry_run
        self.background = background
        self._background_input = None

    def background_controller(self):
        if self._background_input is None:
            from background_input import BackgroundInput
            self._background_input = BackgroundInput(self.game)
        return self._background_input

    def escape(self) -> None:
        if self.dry_run:
            LOGGER.info('DRY RUN Esc')
            return
        if self.background:
            self.background_controller().escape()
            LOGGER.info("background escape completed")
            return
        user32 = ctypes.windll.user32
        if user32.IsIconic(self.game.hwnd):
            raise RuntimeError('Game window is minimized')
        user32.SetForegroundWindow(self.game.hwnd)
        time.sleep(.15)
        if user32.GetForegroundWindow() != self.game.hwnd:
            raise RuntimeError('Game window did not acquire focus')
        user32.keybd_event(win32con.VK_ESCAPE, 0, 0, 0)
        try:
            time.sleep(.07)
        finally:
            user32.keybd_event(win32con.VK_ESCAPE, 0, win32con.KEYEVENTF_KEYUP, 0)
        LOGGER.info('Esc：返回主界面')

    def click(self, relative: Iterable[float], label: str = "") -> None:
        relative = tuple(float(value) for value in relative)
        if len(relative) != 2 or any(not 0 <= value <= 1 for value in relative):
            raise ValueError("Click coordinates must be normalized")
        if self.dry_run:
            LOGGER.info("DRY RUN click %s at %s", label, tuple(relative))
            return
        if self.background:
            self.background_controller().click(relative)
            LOGGER.info("background click completed: %s at %s", label, relative)
            return
        user32 = ctypes.windll.user32
        if user32.IsIconic(self.game.hwnd):
            raise RuntimeError("Game window is minimized")
        user32.SetForegroundWindow(self.game.hwnd)
        time.sleep(0.15)
        if user32.GetForegroundWindow() != self.game.hwnd:
            raise RuntimeError("Game window did not acquire focus")
        x, y = self.game.point(relative)
        point = ctypes.wintypes.POINT(x, y)
        owner = user32.GetAncestor(user32.WindowFromPoint(point), 2)
        if owner != self.game.hwnd:
            raise RuntimeError("Click is covered by another window")
        user32.SetCursorPos(x, y)
        down = _Input(0, _MouseInput(0, 0, 0, 0x0002, 0, None))
        up = _Input(0, _MouseInput(0, 0, 0, 0x0004, 0, None))
        if user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_Input)) != 1:
            raise RuntimeError("Mouse down failed")
        time.sleep(0.07)
        if user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_Input)) != 1:
            raise RuntimeError("Mouse up failed")
        LOGGER.info("click %s at (%s, %s)", label, x, y)

    def scroll(self, relative: Iterable[float], ticks: int, label: str = "") -> None:
        relative = tuple(float(value) for value in relative)
        if len(relative) != 2 or any(not 0 <= value <= 1 for value in relative):
            raise ValueError("Scroll coordinates must be normalized")
        if self.dry_run:
            LOGGER.info("DRY RUN scroll %s by %s ticks", label, ticks)
            return
        if self.background:
            self.background_controller().scroll(relative, ticks)
            LOGGER.info("background scroll completed")
            return
        user32 = ctypes.windll.user32
        if user32.IsIconic(self.game.hwnd):
            raise RuntimeError("Game window is minimized")
        user32.SetForegroundWindow(self.game.hwnd)
        time.sleep(0.15)
        x, y = self.game.point(relative)
        owner = user32.GetAncestor(user32.WindowFromPoint(ctypes.wintypes.POINT(x, y)), 2)
        if owner != self.game.hwnd or user32.GetForegroundWindow() != self.game.hwnd:
            raise RuntimeError("Scroll is covered or game did not acquire focus")
        user32.SetCursorPos(x, y)
        for _ in range(abs(ticks)):
            if user32.GetForegroundWindow() != self.game.hwnd:
                raise RuntimeError("Game focus lost during scroll")
            wheel = _Input(0, _MouseInput(0, 0, 120 if ticks > 0 else 0xffffff88, 0x0800, 0, None))
            if user32.SendInput(1, ctypes.byref(wheel), ctypes.sizeof(_Input)) != 1:
                raise RuntimeError("Mouse wheel failed")
            time.sleep(.08)
        LOGGER.info("scroll %s by %s ticks", label, ticks)

    def drag(self, start: Iterable[float], end: Iterable[float], label: str = "") -> None:
        start, end = tuple(start), tuple(end)
        for point in (start, end):
            if len(point) != 2 or any(not 0 <= float(value) <= 1 for value in point):
                raise ValueError("Drag coordinates must be normalized")
        if self.dry_run:
            LOGGER.info("DRY RUN drag %s from %s to %s", label, start, end)
            return
        if self.background:
            self.background_controller().drag(start, end)
            LOGGER.info("background drag completed")
            return
        user32 = ctypes.windll.user32
        if user32.IsIconic(self.game.hwnd):
            raise RuntimeError("Game window is minimized")
        user32.SetForegroundWindow(self.game.hwnd)
        time.sleep(0.15)
        for point in (start, end):
            x, y = self.game.point(point)
            owner = user32.GetAncestor(user32.WindowFromPoint(ctypes.wintypes.POINT(x, y)), 2)
            if owner != self.game.hwnd:
                raise RuntimeError("Drag is covered by another window")
        if user32.GetForegroundWindow() != self.game.hwnd:
            raise RuntimeError("Game window did not acquire focus")
        x0, y0 = self.game.point(start)
        x1, y1 = self.game.point(end)
        down = _Input(0, _MouseInput(0, 0, 0, 0x0002, 0, None))
        up = _Input(0, _MouseInput(0, 0, 0, 0x0004, 0, None))
        user32.SetCursorPos(x0, y0)
        if user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(_Input)) != 1:
            raise RuntimeError("Mouse down failed")
        try:
            for step in range(1, 13):
                if user32.GetForegroundWindow() != self.game.hwnd:
                    raise RuntimeError("Game focus lost during drag")
                user32.SetCursorPos(round(x0 + (x1 - x0) * step / 12), round(y0 + (y1 - y0) * step / 12))
                time.sleep(0.025)
        finally:
            if user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(_Input)) != 1:
                raise RuntimeError("Mouse up failed")
        LOGGER.info("drag %s", label)


class _MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("mi", _MouseInput)]


class OCRReader:
    def __init__(self):
        # Avoid three ONNX sessions each oversubscribing all CPU cores.
        self.engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1) if RapidOCR is not None else None
        self._frame_cache = {}

    def begin_frame(self):
        self._frame_cache.clear()

    def recognize(self, image, line=False):
        if self.engine is None:
            raise RuntimeError('RapidOCR 不可用；无法识别当前页面')
        key=(image.size,image.mode,line,hashlib.blake2b(image.tobytes(),digest_size=16).digest())
        if key not in self._frame_cache:
            if len(self._frame_cache)>=32:self._frame_cache.clear()
            options={'use_det':False,'use_cls':False} if line else {}
            self._frame_cache[key]=self.engine(np.asarray(image),**options)[0] or []
        return self._frame_cache[key]

    def text(self, image: Image.Image) -> str:
        return "".join(str(item[1]) for item in self.boxes(image))

    def boxes(self, image: Image.Image) -> list:
        if self.engine is None:
            raise RuntimeError("RapidOCR 不可用；无法安全识别当前页面")
        result = self.recognize(image)
        if not result:
            return []
        return result

    def lines(self, image: Image.Image) -> str:
        return "\n".join(str(item[1]) for item in self.boxes(image))

    def integers(self, image: Image.Image) -> list[int]:
        return [int(value) for value in re.findall(r"\d+", self.text(image))]

    def integer_line(self, image: Image.Image) -> int | None:
        if self.engine is None:
            raise RuntimeError("RapidOCR is unavailable")
        result = self.recognize(image,line=True)
        if not result or len(result) != 1:
            return None
        text, confidence = result[0]
        if float(confidence) < 0.95 or re.fullmatch(r"\d{1,2}", str(text).strip()) is None:
            return None
        return int(text)

    def resource_line(self, image: Image.Image) -> tuple[int, int] | None:
        result = self.recognize(image,line=True)
        if not result or len(result) != 1:
            return None
        text, confidence = result[0]
        return parse_resource(str(text)) if float(confidence) >= 0.90 else None

    def single_line(self, image: Image.Image) -> str:
        result = self.recognize(image,line=True)
        if not result or len(result) != 1 or float(result[0][1]) < 0.90:
            return ""
        return str(result[0][0])


def parse_resource(text: str) -> tuple[int, int] | None:
    """Return (required, owned); never infer a resource from a lone number."""
    compact = re.sub(r"\s+", "", text).replace("／", "/")
    if compact.count("/") != 1:
        return None
    matches = re.findall(r"(?<!\d)(\d[\d,]*)/(\d[\d,]*)(?!\d)", compact)
    if len(matches) != 1:
        return None
    return tuple(int(value.replace(",", "")) for value in matches[0])


def parse_daily_remaining(text: str) -> int | None:
    compact = "".join(text.split())
    match = re.search(r"(?:今日|今天)剩余次数[:：]?(\d+)", compact)
    if not match:
        return None
    value = int(match[1])
    return value if 0 <= value <= 10 else None


class HotkeyListener:
    def __init__(self, on_toggle=None):
        self.paused = False
        self.quit_requested = False
        self.resume_generation = 0
        self.on_toggle = on_toggle
        self.listen_enabled = True
        self._thread = threading.Thread(target=self._listen, daemon=True)

    def start(self) -> None:
        if not self.listen_enabled:return
        if self._thread.ident is None:
            self._thread.start()

    def _listen(self) -> None:
        user32 = ctypes.windll.user32
        import hotkey_settings as shortcuts
        settings=shortcuts.load(ROOT)
        previous_pause = previous_quit = False
        while not self.quit_requested:
            pause_down = shortcuts.pressed(settings['toggle'],user32.GetAsyncKeyState)
            quit_down = shortcuts.pressed(settings['stop'],user32.GetAsyncKeyState)
            if pause_down and not previous_pause:
                if self.on_toggle:
                    self.on_toggle()
                else:
                    self.paused = not self.paused
                    if not self.paused:self.resume_generation += 1
                    LOGGER.warning("脚本%s", "已暂停" if self.paused else "已继续")
            if quit_down and not previous_quit:
                self.quit_requested = True
            previous_pause, previous_quit = pause_down, quit_down
            time.sleep(0.08)


def load_config(path: Path | None = None) -> dict[str, Any]:
    config = json.loads((path or ROOT / "config.json").read_text(encoding="utf-8-sig"))
    config['window'].setdefault('client_layout', copy.deepcopy(DEFAULT_LAYOUT))
    config['window'].setdefault('auto_resize', True)
    config['window'].setdefault('target_client_size', [1600, 900])
    config['window'].setdefault('fit_small_screen', True)
    validate_config(config)
    return config


def validate_config(config: dict[str, Any]) -> None:
    if type(config.get("background_input", False)) is not bool:
        raise ValueError("后台输入开关必须为布尔值")
    if 'level_rewards' in config:
        validate_rules(config['level_rewards'])
    training = config.get('character_training')
    if training is not None:
        if (not isinstance(training, dict) or type(training.get('target_level')) is not int or
                not 0 <= training['target_level'] <= 60 or type(training.get('switch_characters')) is not bool or
                type(training.get('test_switch_limit', 0)) is not int or
                not 0 <= training.get('test_switch_limit', 0) <= 1000 or
                (training.get('test_switch_limit') and not training['switch_characters'])):
            raise ValueError('全局角色训练参数无效')
    def coordinates(item: Any, size: int, path: str) -> None:
        if not isinstance(item, list) or len(item) != size:
            raise ValueError(f"{path}: expected {size} normalized coordinates")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in item):
            raise ValueError(f"{path}: coordinates must be in [0, 1]")
        if size == 4 and (item[2] <= item[0] or item[3] <= item[1]):
            raise ValueError(f"{path}: ROI must have positive area")

    def walk(value: Any, path: str = "config") -> None:
        if isinstance(value, dict):
            for name, item in value.items():
                if item is not None and (name.endswith("position") or name.endswith("roi")):
                    size = 4 if name.endswith("roi") else 2
                    coordinates(item, size, f"{path}.{name}")
                if name.endswith("rois"):
                    rois = item.values() if isinstance(item, dict) else item
                    for roi in rois:
                        coordinates(roi, 4, f"{path}.{name}")
                walk(item, f"{path}.{name}")
        elif isinstance(value, list):
            for i, item in enumerate(value):
                walk(item, f"{path}[{i}]")
    walk(config)
    window = config['window']
    if window.get('client_layout'):
        validate_layout(window['client_layout'])
        if window['client_layout']['canonical_size'] != [1626, 971] or window['client_layout']['reference_content_rect'] != [13, 58, 1613, 958]:
            raise ValueError('当前模板需要1626×971参考布局及1600×900内容区')
    for key in ('auto_resize', 'fit_small_screen'):
        if key in window and type(window[key]) is not bool:
            raise ValueError(f'window.{key} 必须是布尔值')
    validate_client_size(window.get('target_client_size', [1600, 900]))
    for name in ("poll_seconds", "action_timeout_seconds", "action_cooldown_seconds", "wanderer_cleanup_minutes"):
        if float(config["timers"][name]) <= 0:
            raise ValueError(f"timers.{name} must be positive")
    if int(config["timers"].get("state_confirm_samples", 2)) < 1:
        raise ValueError("state_confirm_samples must be positive")
    names = [character["name"] for character in config.get("characters", [])]
    multiplier = config.get('reward_multiplier',{})
    if multiplier.get('enabled') and (type(multiplier.get('value')) is not int or multiplier['value'] not in (1,2,3) or not multiplier.get('bar_roi')):
        raise ValueError('Reward multiplier needs a value in [1, 3] and bar ROI')
    scan = config.get('character_scan',{})
    if scan.get('enabled'):
        coordinates(scan.get('roster_roi'),4,'character_scan.roster_roi')
        coordinates(scan.get('scroll_position'),2,'character_scan.scroll_position')
    if len(names) != len(set(names)):
        raise ValueError("Character names must be unique")
    features = config.get("features", {})
    boss = config.get('event_boss')
    if boss is not None:
        if type(boss.get('duel_limit')) is not int or not 1 <= boss['duel_limit'] <= 10000:
            raise ValueError('活动boss次数请输入1～10000')
        if config.get('task_training') or config.get('blue_training') or config.get('red_level_goal'):
            raise ValueError('活动boss不能同时执行角色训练')
        if any(features.get(key) for key in ('gate_farming', 'wanderer_cleanup', 'character_switching')):
            raise ValueError('活动boss需要独立执行')
        if config.get('deck', {}).get('mode') != 'native':
            raise ValueError('活动boss使用内置自动战斗')
    gates = config.get("gates", {})
    if gates.get("priority", "blue") not in ("blue", "red"):
        raise ValueError("Gate priority must be blue or red")
    for kind, resource_count in (("blue", 2), ("red", 1)):
        gate = gates.get(kind, {})
        if gate.get("enabled") and (not gate.get("position") or len(gate.get("resource_rois", [])) != resource_count):
            raise ValueError(f"Enabled {kind} gate needs selector position and {resource_count} resource ROIs")
    if features.get("gate_farming") and not any(gates.get(kind, {}).get("enabled") for kind in ("blue", "red")):
        raise ValueError("Gate farming needs at least one enabled gate")
    level_goal = config.get("red_level_goal")
    training = config.get("blue_training") or config.get("task_training")
    if training is not None:
        if level_goal is not None:
            raise ValueError("Blue training and red level goal are mutually exclusive")
        target = training.get("target_level")
        if isinstance(target, bool) or not isinstance(target, int) or not 1 <= target <= 60:
            raise ValueError("Blue training target must be an integer in [1, 60]")
        if not config.get("task_training") and not all(features.get(name) for name in ("gate_farming", "character_switching", "wanderer_cleanup")):
            raise ValueError("Blue training needs cleanup, gates, and character switching")
        if not config.get("task_training") and (not gates.get("blue", {}).get("enabled") or gates.get("red", {}).get("enabled") or gates.get("priority") != "blue"):
            raise ValueError("Blue training must use blue gates only")
        if not config.get("task_training") and config["timers"]["wanderer_cleanup_minutes"] != 240:
            raise ValueError("Blue training cleanup interval must be four hours")
        if not config.get('task_training') and config.get("deck", {}).get("mode") != "native":
            raise ValueError("Blue training requires native auto-duel")
        retry = training.get("gate_retry_seconds", 600)
        if isinstance(retry, bool) or not isinstance(retry, (int, float)) or not 60 <= retry <= 86400:
            raise ValueError("Blue gate retry interval must be in [60, 86400] seconds")
        for state in ("character_page", "level_reward"):
            if not config.get("character_level_rois", {}).get(state) or not config.get("character_name_rois", {}).get(state):
                raise ValueError("Blue training needs calibrated character identity and level ROIs")
    if level_goal is not None:
        target = level_goal.get("target_level")
        if isinstance(target, bool) or not isinstance(target, int) or not 1 <= target <= 60:
            raise ValueError("Red gate target level must be an integer in [1, 60]")
        if not features.get("gate_farming") or not gates.get("red", {}).get("enabled") or gates.get("blue", {}).get("enabled") or gates.get("priority") != "red":
            raise ValueError("Red level goal must enable red-only gate farming")
        if features.get("character_switching") or features.get("wanderer_cleanup"):
            raise ValueError("Red level goal must not switch characters or clean wanderers")
        if not names:
            raise ValueError("Red level goal needs calibrated character identity names")
        for state in ("character_page", "level_reward"):
            if not config.get("character_level_rois", {}).get(state) or not config.get("character_name_rois", {}).get(state):
                raise ValueError("Red level goal needs character identity and level ROIs")
    characters = [c for c in config.get("characters", []) if c.get("enabled")]
    if features.get("character_switching") and not config.get('character_scan', {}).get('enabled'):
        if not characters:
            raise ValueError("Character switching needs configured target characters")
        for character in characters:
            if not 1 <= int(character.get("target_level", 0)) <= 60:
                raise ValueError("Enabled characters need a target level in [1, 60]")
            if not character.get("portrait") or not character.get("roster_level_roi") or not character.get("select_position"):
                raise ValueError("Character selection must be calibrated")
            if not character.get("selection_verified") and training is None:
                raise ValueError("Character selection must be verified")
            if training and character["target_level"] != training["target_level"]:
                if not config.get("task_training"):
                    raise ValueError("Blue training characters must share the configured target level")
    if features.get("wanderer_cleanup"):
        cleanup = config.get("cleanup", {})
        if not cleanup.get("enabled") or not cleanup.get("targets"):
            raise ValueError("Wanderer cleanup needs calibrated target images")
        for name in ("search_roi", "scene_marker_roi"):
            coordinates(cleanup.get(name), 4, f"cleanup.{name}")
        if int(cleanup.get("scene_count", 0)) < 1:
            raise ValueError("Cleanup scene_count must be positive")
        for target in cleanup["targets"]:
            if not target.get("reference") or not target.get("name") or not target.get("roi"):
                raise ValueError("Cleanup targets need reference image, name, and ROI")
    deck = config.get("deck", {})
    if deck.get("mode", "native") not in ("native", "manual"):
        raise ValueError("Deck mode must be native or manual")
    if features.get("equip_cards") and not deck.get("enabled"):
        raise ValueError("Automatic play needs deck.enabled")
    if deck.get("mode") == "manual":
        profile = deck.get("manual_profile", {})
        if not profile.get("verified"):
            raise ValueError("Manual screen profile must be calibrated")
        if profile.get('click_layout'):
            for name in ('controls_roi','turn_roi','card_info_roi','own_roi','enemy_roi','hand_roi','selection_roi'):
                coordinates(profile.get(name),4,f'manual.{name}')
            for name in ('phase_position','dismiss_position'):
                coordinates(profile.get(name),2,f'manual.{name}')
            return
        for name in ("controls_roi", "turn_roi", "card_info_roi", "selected_level_roi"):
            coordinates(profile.get(name), 4, f"deck.manual_profile.{name}")
        coordinates(profile.get("direct_attack_position"), 2, "deck.manual_profile.direct_attack_position")
        if not profile.get("own_slots") or not profile.get("enemy_slots"):
            raise ValueError("Manual play needs field slot markers")
        if not profile.get("hand_slots"):
            raise ValueError("Manual play needs hand slot markers")
        for slot in profile["hand_slots"] + profile["own_slots"] + profile["enemy_slots"]:
            coordinates(slot.get("position"), 2, "manual.slot.position")
            if not slot.get("occupied_marker"):
                raise ValueError("Manual slots need an occupied marker")
        for slot in profile["own_slots"] + profile["enemy_slots"]:
            if not slot.get("empty_marker") or not slot.get("id"):
                raise ValueError("Field slots need empty markers and unique IDs")


def red_gate_level_config(config: dict[str, Any], target_level: int) -> dict[str, Any]:
    """Build an isolated run configuration without rewriting the user's defaults."""
    result = copy.deepcopy(config)
    result.pop("blue_training", None)
    result["features"].update(gate_farming=True, character_switching=False, wanderer_cleanup=False, equip_cards=True)
    result["gates"]["priority"] = "red"
    result["gates"]["red"]["enabled"] = True
    result["gates"]["blue"]["enabled"] = False
    result["deck"].update(enabled=True, mode="native")
    result["red_level_goal"] = {"target_level": target_level}
    validate_config(result)
    return result


def blue_training_config(config: dict[str, Any], target_level: int = 39) -> dict[str, Any]:
    result = copy.deepcopy(config)
    result.pop("red_level_goal", None)
    result["features"].update(gate_farming=True, character_switching=True, wanderer_cleanup=True, equip_cards=True)
    result["gates"]["priority"] = "blue"
    result["gates"]["blue"]["enabled"] = True
    result["gates"]["red"]["enabled"] = False
    result["cleanup"]["enabled"] = True
    result["timers"]["wanderer_cleanup_minutes"] = 240
    result["deck"].update(enabled=True, mode="native")
    result["blue_training"] = {"target_level": target_level, "gate_retry_seconds": 600}
    result["actions"]["home_gate_scene"] = {"position": [0.344, 0.955], "label": "返回传送门主场景"}
    result["gate_home_marker"] = {"reference": "diagnostics/home_character.png", "roi": [0.30, 0.934, 0.395, 0.986], "threshold": 0.90}
    # Keep calibration flags intact: a run profile never certifies a portrait click.
    candidates = [character for character in result["characters"] if character.get("enabled")]
    if not candidates:
        candidates = result["characters"]
    for character in candidates:
        character["enabled"] = True
        character["target_level"] = target_level
    validate_config(result)
    return result


class ProgressStore:
    def __init__(self, path: Path, read_only: bool = False):
        self.path = path
        self.read_only = read_only
        self.data: dict[str, Any] = {"version": 1, "current_character": None, "levels": {}, "last_cleanup_at": None}
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("version") != 1 or not isinstance(saved.get("levels"), dict):
                raise ValueError("Unsupported or damaged progress file")
            if any(not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 60 for level in saved["levels"].values()):
                raise ValueError("Invalid character level in progress file")
            self.data.update(saved)

    def save(self) -> None:
        if self.read_only:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.path)

    def update_character(self, name: str, level: int | None = None) -> None:
        if level is not None and not 1 <= level <= 60:
            raise ValueError("Invalid observed character level")
        self.data["current_character"] = name
        if level is not None:
            self.data["levels"][name] = level
        self.save()

    def completed(self, character: dict[str, Any]) -> bool:
        target = int(character.get("target_level", 0))
        if character["name"] in self.data.get("maxed_characters", []):
            return True
        return target > 0 and self.data["levels"].get(character["name"], 0) >= target


class DuelAssistant:
    # Coordinates are enabled only for controls visually checked in supplied screenshots.
    VERIFIED_CONTINUE = {
        ScreenState.RESULT: ((0.50, 0.94), "胜负结果-好"),
        ScreenState.LEVEL_REWARD: ((0.50, 0.95), "角色奖励-下一步"),
        ScreenState.ACTIVITY_REWARD: ((0.50, 0.70), "活动积分-好"),
    }

    def __init__(self, config: dict[str, Any], dry_run: bool = True, ocr=None):
        hwnd = find_game_window(config["window"]["title_contains"])
        if hwnd is None:
            raise RuntimeError("没有找到唯一的 Steam 游戏窗口")
        self.config = config
        self.pve_win_session = PveWinSession()
        self.owned_duel_active = False
        self.game = GameWindow(hwnd, config['window'].get('client_layout'))
        self.display_profile = None
        self._display_signature = None
        self.grabber = ScreenGrabber(self.game)
        self.input = InputController(self.game, dry_run=dry_run, background=config.get("background_input", False))
        self.ocr = ocr if ocr is not None else OCRReader()
        self.hotkeys = HotkeyListener()
        self.dry_run = dry_run
        self.last_state = ScreenState.UNKNOWN
        self.same_state_count = 0
        self.last_action_at = 0.0
        self.last_cleanup_at = 0.0
        self.progress = ProgressStore(ROOT / config.get("progress_file", "progress.json"), read_only=dry_run)
        self.confirmed_character: str | None = None
        self.task_level_check_pending = False
        self.task_level_check_started_at = None
        self.pending_character: str | None = None
        self.pending_roster_level = None
        self.global_training = config.get('character_training')
        self.training_session = {'switches': [], 'qualified_switches': []}
        self.global_training_complete = False
        self.training_start_level = None
        self.switch_origin = None
        self.settlement_level_pending = False
        self.generic_roster_seen = set()
        self.generic_roster_wrapped = False
        self.generic_roster_last_page = None
        self.generic_roster_scrolls = 0
        self.reward_selection = None
        self.cleanup_reward_override = None
        self.red_reward_override = None
        self.reward_selection_attempts = 0
        self.reward_bar_missing_samples = 0
        self.verified_gate_multiplier = None
        self.level_candidate: tuple[str, int] | None = None
        self.level_candidate_samples = 0
        self.requested_gate: str | None = None
        self.active_gate: str | None = None
        self.blue_scans = 0
        self.blue_target_world_selected = False
        self.blue_target_duel_opened = False
        self.blue_target_last_opponent = None
        self.blue_target_wait_since = None
        self.blue_target_scroll_down = False
        self.gate_level_wait_since = None
        self.gate_level_clicked = False
        self.blue_exhausted_date: str | None = None
        self.red_exhausted_date: str | None = None
        self.resource_blocked_until: dict[str, float] = {}
        self.auto_duel_started_at: float | None = None
        self.state_since = time.monotonic()
        self.action_count = 0
        self.last_action_signature: tuple[str, str] | None = None
        self.repeated_actions = 0
        self.observed_text = ""
        self.cleanup_active = False
        self.cleanup_scene = 0
        self.cleanup_returning = False
        self.visual_cache: dict[str, Image.Image] = {}
        self.portrait_finder = PortraitFinder(ROOT)
        self.gate_menu_finder = GateMenuFinder(ROOT)
        self.gate_menu_scrolls = 0
        self.gate_menu_before = None
        self.gate_menu_top_samples = 0
        self.fixed_empty_samples = 0
        self.manual_policy = SimpleEquipPolicy(config.get("deck", {}).get("manual_profile", {}))
        self.click_policy = ClickDuelPolicy(config.get('deck',{}).get('manual_profile',{}))
        self.manual_in_use = config.get('deck',{}).get('mode')=='manual'
        self.manual_started_at: float | None = None
        self.pending_wanderer: tuple[float, float] | None = None
        self.pending_cleanup_kind = 'standard'
        self.extra_entry_retries = 0
        self.pending_cost = ()
        self.metrics = None
        self.cleanup_completed_duels = 0
        self.cleanup_started_at: float | None = None
        self.cleanup_idle_until = 0.0
        self.cleanup_once = False
        self.cleanup_finished = False
        self.scene_waiting = False
        self.scene_before: np.ndarray | None = None
        self.wanderer_before: np.ndarray | None = None
        self.wanderer_result_seen = False
        self.bad_wanderer_positions: set[tuple[int, int, int]] = set()
        self.red_level_goal = config.get("red_level_goal")
        self.goal_character: str | None = None
        self.goal_reached = False
        self.goal_finished = False
        self.blue_training = config.get("blue_training") or config.get("task_training")
        self.training_kind = (self.blue_training or {}).get("gate_kind", "blue")
        self.task_yield_requested = False
        self.task_yielded = False
        self.duels_completed = 0
        self.result_counted = False
        self.training_finished = False
        self.roster_candidate: tuple | None = None
        self.roster_candidate_samples = 0
        self.last_training_wait_log_at = 0.0
        self.pause_reason = ""
        self.pause_after_home = None
        self.navigation_enabled = False
        self.home_entry_pending = False
        self.home_entry_started_at = 0.0
        self.home_entry_reason = ""
        self.unknown_since = None
        self.escape_recovery_active = False
        self.escape_attempts = 0
        self.task_resume_pending = False
        self.selection_recheck_pending = False
        self.recovery_attempts = 0
        self.recovering_home = False
        self.gate_selection_required = False
        self.event_boss = config.get('event_boss')
        self.boss_rescue_pending = False
        self.boss_wait_until = 0.0
        self.boss_last_request_at = 0.0
        self.boss_route = None
        self.boss_blocked_until = {}
        self.reset_boss_scan()
        self.reward_ledger = None
        self.roster_audit = None
        self.pending_reward_id = None
        self.network_retry_count = 0
        self.network_retry_at = 0.0
        self.network_disconnected_at = None
        self.title_reentry_started_at = None
        self.title_reentry_retry_at = 0.0
        self.title_reentry_attempts = 0
        self._frame_boxes = None
        self._frame_image = None

    def read_roster(self, image):
        boxes=self._frame_boxes if self._frame_image is image else None
        # Missing gold level labels affect automatic switching as well as
        # audits. Re-read missing cells in both workflows.
        settings=dict(self.config['character_scan'])
        settings.setdefault('cell_level_fallback', True)
        if self.roster_audit:settings['cell_level_fallback']=True
        return roster_entries(image,self.ocr,settings,boxes=boxes)

    def handle_network_retry(self, image, boxes, now):
        recovery = self.config.get('recovery', {'enabled': True, 'attempts': 3})
        if not recovery['enabled']:
            self.pause_with_diagnostic('recovery_disabled')
            return
        if self.network_retry_count >= recovery['attempts'] and now >= self.network_retry_at:
            self.pause_with_diagnostic('network_retry_limit')
            return
        if self.network_disconnected_at is None:
            self.network_disconnected_at=now
        if now < self.network_retry_at:
            return
        point=text_target(boxes or [],['重试','重新连接'],[.30,.25,.71,.85],image.size,min_confidence=.6)
        if point is None:
            if now-self.network_disconnected_at>=35:self.pause_with_diagnostic('network_retry_button_unreadable')
            return
        # A modal can remain for hours. It is not a failed navigation action.
        self.last_state=ScreenState.NETWORK_RETRY
        self.last_action_signature=None
        self.repeated_actions=0
        if self.perform_click(point,'网络断线-重试'):
            self.network_retry_count+=1
            self.network_retry_at=now+min(30,2**min(self.network_retry_count,5))
            LOGGER.info('网络重连第%s次，等待服务器响应',self.network_retry_count)

    def finish_network_recovery(self, now):
        if self.network_disconnected_at is None:return
        elapsed=now-self.network_disconnected_at
        # Offline time must not trigger duel/HOME/audit timeouts on recovery.
        self.state_since=now
        if self.auto_duel_started_at is not None:self.auto_duel_started_at+=elapsed
        if self.manual_started_at is not None:self.manual_started_at+=elapsed
        if self.home_entry_pending:self.home_entry_started_at=now
        if self.task_level_check_started_at is not None:self.task_level_check_started_at=now
        if self.roster_audit:
            self.roster_audit.changed_at=now
            self.roster_audit.started_at+=elapsed
        self.network_disconnected_at=None
        self.network_retry_count=0;self.network_retry_at=0
        self.last_action_signature=None;self.repeated_actions=0
        LOGGER.info('网络已恢复，重新识别当前页面继续任务')

    def request_home_entry(self, reason: str, interrupted: bool = False) -> None:
        """Start one bounded return to the shared HOME task entry."""
        self.pve_win_session.reset()
        if interrupted:
            self.task_resume_pending = True
        if self.roster_audit:
            self.roster_audit.interrupt(self)
        self.home_entry_pending = True
        self.red_reward_override = None
        self.verified_gate_multiplier = None
        self.home_entry_started_at = time.monotonic()
        self.home_entry_reason = reason
        self.last_action_signature = None
        self.repeated_actions = 0
        LOGGER.info("%s：返回主界面并确认HOME新UI", reason)

    def is_new_home(self, image: Image.Image) -> bool:
        marker = self.config.get("cleanup", {}).get("fixed_home", {}).get("home_marker", {})
        return "WORLD" in self.observed_text.upper() or self.visual_match(image, marker)

    def enter_task_home(self, image: Image.Image, state: ScreenState, boxes, now: float) -> bool:
        if not self.home_entry_pending:
            return False
        # Finish battles and settlement through the regular handlers so counts,
        # character levels and pending wanderer results remain authoritative.
        if state in (ScreenState.DUEL_RUNNING, ScreenState.RESULT, ScreenState.LEVEL_REWARD,
                     ScreenState.LEVEL_UP_NOTICE, ScreenState.REWARD_ANIMATION, ScreenState.SCORE,
                     ScreenState.ACTIVITY_REWARD, ScreenState.ITEM_REWARD, ScreenState.ITEM_REWARD_NEXT,
                     ScreenState.DIALOG, ScreenState.EVENT_BOSS_FINISH, ScreenState.EVENT_BOSS_PARTICIPANTS):
            self.home_entry_started_at = now
            return False
        if now - self.home_entry_started_at > float(self.config.get("navigation", {}).get("return_timeout_seconds", 120)):
            self.pause_with_diagnostic("home_return_failed")
            return True
        if state == ScreenState.HOME:
            if self.is_new_home(image):
                if self.task_resume_pending:
                    self.resume_interrupted_task(now)
                self.home_entry_pending = False
                self.auto_duel_started_at = None
                self.owned_duel_active = False
                self.boss_rescue_pending = False
                self.recovering_home = False
                self.escape_recovery_active = False
                self.escape_attempts = 0
                self.requested_gate = self.active_gate = None
                self.gate_menu_scrolls = self.gate_menu_top_samples = self.blue_scans = 0
                self.gate_menu_before = None
                self.blue_target_scroll_down = False
                self.blue_target_world_selected = self.blue_target_duel_opened = False
                self.generic_roster_seen.clear()
                self.generic_roster_scrolls = 0
                self.generic_roster_last_page = None
                self.generic_roster_wrapped = False
                # Keep successful settlements for cleanup_wanderers to consume.
                if self.pending_wanderer and not self.wanderer_result_seen:
                    self.pending_wanderer = None
                    self.fixed_empty_samples = 0
                self.last_action_signature = None
                self.repeated_actions = 0
                self.state_since = now
                LOGGER.info("已确认HOME新UI，开始/恢复任务")
                if self.pause_after_home:
                    reason = self.pause_after_home
                    self.pause_after_home = None
                    self.pause_with_diagnostic(reason)
                return True
            if "HOME" in self.observed_text.upper():
                if not self.click_configured("home_layout_toggle"):
                    self.pause_with_diagnostic("home_toggle_unconfigured")
            else:
                # OCR may omit WORLD for a frame during banner animation.
                # Wait for fresh evidence; the return timeout above still bounds
                # unreadable pages, and no navigation input is sent here.
                LOGGER.debug("HOME布局文字暂不完整，等待下一帧确认")
            return True
        if state == ScreenState.CHARACTER_SELECT:
            action = "character_close"
            if not self.task_resume_pending:
                self.pending_character = None
        elif state == ScreenState.DUEL_READY and self.event_boss:
            # Matchmaking overlays cover the visible back button. Esc is the
            # game's cancel/back action and remains private in background mode.
            if now - self.last_action_at >= 4:
                self.input.escape()
                self.last_action_at = now
            return True
        elif state in (ScreenState.CHARACTER_PAGE, ScreenState.GATE_LIST, ScreenState.GATE_SWITCH,
                       ScreenState.GATE_DETAIL, ScreenState.DUEL_READY, ScreenState.REWARD_MULTIPLIER,
                       ScreenState.EVENT_BOSS):
            action = "portal_back"
        else:
            position = text_target(boxes, ["返回", "关闭"], [0.30, 0.06, 0.71, 0.99], image.size) if boxes else None
            if position:
                self.perform_click(position, "恢复任务-返回主界面")
            return True
        if self.configured_action(action) is None:
            self.pause_with_diagnostic("home_return_unconfigured")
        else:
            self.click_configured(action)
        return True

    def resume_interrupted_task(self, now):
        """Discard stale UI state, preserving completed battles and goals."""
        self.task_resume_pending=False
        self.auto_duel_started_at=None
        self.manual_started_at=None
        self.manual_in_use=self.config.get('deck',{}).get('mode')=='manual'
        self.manual_policy.reset()
        self.click_policy.reset()
        self.reset_boss_scan()
        self.boss_rescue_pending=False
        self.boss_route=None
        self.boss_last_request_at=0
        self.boss_wait_until=0
        self.scene_waiting=False
        self.scene_before=None
        self.cleanup_returning=False
        self.cleanup_scene=0
        self.fixed_empty_samples=0
        self.bad_wanderer_positions.clear()
        if self.cleanup_active:
            self.cleanup_started_at=now
        if self.task_level_check_pending:
            self.task_level_check_started_at=None
        if self.pending_character:
            self.selection_recheck_pending=True
            self.task_level_check_pending=True
            self.task_level_check_started_at=None
        if self.roster_audit:
            self.roster_audit.resume(now)
        LOGGER.info('中断恢复完成：继续%s；已结算%s场，路人已结算%s场',
                    '角色扫描' if self.roster_audit else '活动boss' if self.event_boss else '当前任务',
                    self.duels_completed,self.cleanup_completed_duels)

    def begin_task_level_check(self):
        self.task_level_check_pending = True
        self.task_level_check_started_at = None
        self.confirmed_character = None
        self.pending_character = None
        self.pending_roster_level = None
        self.level_candidate = None
        self.level_candidate_samples = 0

    def check_task_level(self, image, state, now):
        """Read the character page before any task, including cleanup and boss."""
        if not self.task_level_check_pending:
            return False
        if state in (ScreenState.HOME, ScreenState.CHARACTER_PAGE):
            if self.task_level_check_started_at is None:
                self.task_level_check_started_at = now
            if now - self.task_level_check_started_at > 60:
                self.pause_with_diagnostic('task_start_level_unreadable')
                return True
            if state == ScreenState.HOME:
                if not self.click_configured('character_open'):
                    self.pause_with_diagnostic('character_open_unconfigured')
                return True
            if self.observe_character(image, state) is True:
                self.task_level_check_pending = False
                level = self.progress.data['levels'][self.confirmed_character]
                LOGGER.info('任务开始前确认角色：%s，等级%s', self.confirmed_character, level)
                self.request_home_entry('角色等级确认完成')
            return True
        # An interrupted battle must settle first. Other navigation returns HOME.
        if state in (ScreenState.GATE_LIST, ScreenState.GATE_SWITCH, ScreenState.GATE_DETAIL,
                     ScreenState.CHARACTER_SELECT, ScreenState.DUEL_READY,
                     ScreenState.REWARD_MULTIPLIER, ScreenState.EVENT_BOSS):
            self.request_home_entry('任务前读取角色等级')
            return True
        return False

    def wait_for_boss_control(self, reason, now):
        # A transient OCR miss is common with glowing labels. Retry briefly,
        # then use the normal bounded HOME recovery rather than wait forever.
        if now - self.state_since >= 20:
            self.pause_with_diagnostic(reason)

    def reset_boss_scan(self):
        self.boss_scan_top_pending = True
        self.boss_scan_steps = 0
        self.boss_scan_signature = None
        self.boss_scan_stable = 0
        self.boss_scan_complete = False
        self.boss_special_section = False
        self.boss_scan_action_at = 0.0

    def scroll_boss_page(self, ticks, now, label):
        if self.hotkeys.quit_requested or self.hotkeys.paused:
            return
        self.input.scroll((.60, .80), ticks, label)
        self.boss_scan_action_at = time.monotonic()
        self.last_action_at = self.boss_scan_action_at
        self.last_action_signature = None
        self.repeated_actions = 0
        self.state_since = now

    def choose_boss_entrance(self, image, boxes, now):
        if now - self.boss_scan_action_at < .8:
            return
        if self.boss_wait_until and now >= self.boss_wait_until:
            self.reset_boss_scan()
            self.boss_wait_until = 0
        if self.boss_scan_top_pending:
            self.scroll_boss_page(60, now, '活动boss检查页面顶部')
            self.boss_scan_top_pending = False
            return
        candidates = boss_entrances(boxes, image.size, self.boss_special_section)
        headings = [label for label, _, _ in visible_rows(boxes, image.size)
                    if label in ('特殊救援', '普通救援', '救援')]
        if headings:
            self.boss_special_section = headings[-1] == '特殊救援'
        # Reaching the normal-rescue heading after a top-first scan proves
        # that priority sections have been examined. Do not scroll to the
        # bottom twice merely to rediscover these same free buttons.
        normal_section_reached = bool(headings and headings[-1] in ('普通救援', '救援'))
        waiting = []
        for candidate in candidates:
            if self.boss_blocked_until.get(candidate.route, 0) > now:
                continue
            if candidate.route == 'normal' and not (self.boss_scan_complete or normal_section_reached):
                continue
            if candidate.route == 'normal' and now < self.boss_wait_until:
                continue
            if candidate.route != 'own':
                panel_text = ''.join(self.ocr.text(crop(image, candidate.panel)).split())
                seconds = rescue_seconds(panel_text)
                if seconds:
                    waiting.append(seconds)
                    continue
                # A card for another player's existing boss is not a free
                # rescue entrance. Verify cost beside this specific button.
                if '无消费' not in panel_text:
                    continue
            if now - self.boss_last_request_at < 2:
                return
            label = {'own': '进入自己的活动boss', 'special': '进入特殊救援决斗',
                     'normal': '进入免费救援决斗'}[candidate.route]
            if self.perform_click(candidate.point, label):
                self.boss_wait_until = 0
                self.boss_route = candidate.route
                self.boss_rescue_pending = True
                self.result_counted = False
                self.boss_last_request_at = self.last_action_at
            return
        if self.boss_scan_complete:
            if now < self.boss_wait_until:
                self.state_since = now
                return
            if waiting:
                self.boss_wait_until = now + min(min(waiting), 5)
                LOGGER.info('当前救援入口CD，%s秒后从顶部检查自己的boss和特殊救援', min(min(waiting), 5))
                self.state_since = now
            else:
                self.wait_for_boss_control('boss_rescue_button_unreadable', now)
            return
        signature = scan_signature(boxes, image.size)
        self.boss_scan_stable = self.boss_scan_stable + 1 if signature and signature == self.boss_scan_signature else 0
        self.boss_scan_signature = signature
        if self.boss_scan_stable >= 2:
            self.boss_scan_complete = True
            self.choose_boss_entrance(image, boxes, now)
            return
        if self.boss_scan_steps >= 10:
            self.pause_with_diagnostic('boss_rescue_button_unreadable')
            return
        self.boss_scan_steps += 1
        self.scroll_boss_page(-12, now, '活动boss向下查找特殊救援与普通救援')

    def process_event_boss(self, image, state, boxes, now):
        """Own boss, special rescue, then free rescue; share settlements."""
        # A newly selected gate/cleanup task can inherit the previous raid's
        # settlement. Finish it without starting another raid or counting it.
        if state == ScreenState.EVENT_BOSS_FINISH and (self.event_boss or self.home_entry_pending):
            self.perform_click((.5, .45), '确认完成救援或讨伐')
            return True
        if state == ScreenState.EVENT_BOSS_PARTICIPANTS and (self.event_boss or self.home_entry_pending):
            point = text_target(boxes or [], ['下一步'], [.40, .90, .60, .99], image.size, min_confidence=.65)
            if point is None:
                self.wait_for_boss_control('boss_participants_next_unreadable', now)
            else:
                self.perform_click(point, '救援参战者-下一步')
            return True
        if not self.event_boss or self.pending_wanderer:
            return False
        if state in (ScreenState.GATE_LIST, ScreenState.GATE_SWITCH, ScreenState.GATE_DETAIL,
                     ScreenState.CHARACTER_PAGE, ScreenState.CHARACTER_SELECT, ScreenState.REWARD_MULTIPLIER):
            self.pause_with_diagnostic('boss_navigation_diverged')
            return True
        if state in (ScreenState.HOME, ScreenState.EVENT_BOSS) and self.task_yield_requested:
            if state != ScreenState.HOME:
                self.request_home_entry('活动boss本轮结束')
                self.enter_task_home(image, state, boxes, now)
            else:
                self.task_yielded = True
            return True
        if state == ScreenState.HOME:
            self.boss_rescue_pending = False
            self.reset_boss_scan()
            settings = self.config.get('cleanup', {}).get('fixed_home')
            if settings and now-self.boss_last_request_at >= 2:
                targets = self.portrait_finder.home_targets(image, settings, self.ocr)
                if any(t.name=='event' for t in targets):
                    self.cleanup_active = True
                    self.cleanup_started_at = now
                    return self.cleanup_fixed_home(image, targets, event_only=True)
            # Inspected HOME lower-right RAID DUEL event tile, outside the gate tile.
            if now - self.boss_last_request_at >= 2:
                self.perform_click((.655, .754), '打开活动boss页面')
                self.boss_last_request_at = self.last_action_at
            return True
        if state == ScreenState.EVENT_BOSS:
            if self.boss_rescue_pending and not self.result_counted and now - self.boss_last_request_at < 30:
                return True
            self.auto_duel_started_at = None
            if self.boss_rescue_pending:
                self.reset_boss_scan()
            self.boss_rescue_pending = False
            self.choose_boss_entrance(image, boxes or [], now)
            return True
        if state == ScreenState.RESOURCE_NOTICE:
            # Skip only the exhausted route, allowing special/free rescue to
            # continue. Never click a shop or replenish button.
            point = text_target(boxes or [], ['好', '关闭', '返回'], [.30,.25,.71,.96], image.size, min_confidence=.65)
            if point is None:
                self.wait_for_boss_control('boss_rescue_button_unreadable', now)
            elif self.perform_click(point, '关闭活动boss资源不足提示'):
                if self.boss_route:
                    self.boss_blocked_until[self.boss_route] = now + 60
                self.boss_rescue_pending = False
                self.reset_boss_scan()
                self.request_home_entry('活动boss资源不足，重新选择可用救援')
            return True
        if state == ScreenState.DIALOG:
            if not self.boss_rescue_pending:
                self.request_home_entry('活动boss重新确认救援入口')
            self.click_configured('dialog_next')
            return True
        if state == ScreenState.DUEL_READY:
            if not self.boss_rescue_pending:
                self.request_home_entry('活动boss重新确认救援入口')
                self.enter_task_home(image, state, boxes, now)
                return True
            if self.auto_duel_started_at is not None:
                # The server matchmaking overlay may legitimately last minutes;
                # Esc does not cancel it. Keep the original battle ownership
                # and memory session until it starts, bounded by duel timeout.
                searching = '正在寻找' in getattr(self, 'observed_text', '')
                if searching and now - self.auto_duel_started_at <= float(self.config['timers'].get('duel_timeout_seconds', 600)):
                    return True
                # A queued rescue can disappear after the click, leaving the
                # ready page visible forever. Re-enter rather than waiting for
                # battle/result handlers which cannot run on this page.
                if now - self.auto_duel_started_at > 45:
                    self.request_home_entry('活动boss自动决斗未进入战斗，重新选择救援', interrupted=True)
                    self.enter_task_home(image, state, boxes, now)
                return True
            point = text_target(boxes or [], ['自动决斗'], [.50, .80, .71, .94], image.size, min_confidence=.7)
            if point is None:
                self.wait_for_boss_control('boss_auto_duel_unreadable', now)
            elif self.perform_click(point, '活动boss自动决斗'):
                self.auto_duel_started_at = now
                self.result_counted = False
                self.arm_pve_memory_win(now)
            return True
        if state == ScreenState.DUEL_RUNNING:
            self.auto_duel_started_at = now
            return True
        return False

    def block_blue_gate(self, reason: str) -> None:
        retry_key = f"{self.training_kind}_gate_retry_at"
        self.progress.data[retry_key] = time.time() + float(self.blue_training.get("gate_retry_seconds", 600))
        self.progress.data["blue_gate_wait_reason"] = reason
        self.progress.save()
        self.active_gate = None
        if self.config.get("task_training"):
            self.task_yield_requested = True
        LOGGER.info("%s暂不可用：%s；返回HOME，稍后重新检查", "红门" if self.training_kind == "red" else "蓝门", reason)

    def training_gate_waiting(self) -> bool:
        now = time.time()
        return self.blue_training is not None and self.progress.data.get(f"{self.training_kind}_gate_retry_at", 0) > now

    def log_training_wait(self) -> None:
        now = time.time()
        if now - self.last_training_wait_log_at >= 60:
            retry = self.progress.data.get("blue_gate_retry_at", now)
            last = self.progress.data.get("last_cleanup_at")
            cleanup_at = None if last is None else datetime.fromtimestamp(last + 4 * 3600).isoformat(timespec="seconds")
            LOGGER.info("等待蓝门重试至 %s；下轮路人清理 %s", datetime.fromtimestamp(retry).isoformat(timespec="seconds"), cleanup_at)
            self.last_training_wait_log_at = now

    def close_skill_panel(self, image: Image.Image, boxes: list | None) -> bool:
        if not boxes:
            return False
        button = text_target(boxes, ["技能列表"], [0.71, 0.92, 1.0, 0.99], image.size)
        heading = any(np.asarray(box)[0, 0] > image.width * 0.71 and np.asarray(box)[0, 1] < image.height * 0.15 and "技能列表" in str(label) for box, label, confidence in boxes)
        return bool(button and heading and self.perform_click(button, "收起角色技能侧栏"))

    def observe_goal_character(self, image: Image.Image, state: ScreenState) -> bool | None:
        previous = self.confirmed_character
        observed = self.observe_character(image, state)
        if not observed:
            return observed
        if self.goal_character is None:
            if state != ScreenState.CHARACTER_PAGE:
                self.confirmed_character = previous
                return False
            self.goal_character = self.confirmed_character
            LOGGER.info("红门等级目标：角色 %s，目标 %s 级", self.goal_character, self.red_level_goal["target_level"])
        elif self.confirmed_character != self.goal_character:
            self.confirmed_character = previous
            return False
        level = self.progress.data["levels"][self.goal_character]
        if level >= self.red_level_goal["target_level"]:
            self.goal_reached = True
        LOGGER.info("角色 %s 当前 %s 级，目标 %s 级", self.goal_character, level, self.red_level_goal["target_level"])
        return True

    def verified_action(self, state: ScreenState) -> tuple[tuple[float, float], str] | None:
        names = {
            ScreenState.RESULT: "result_ok",
            ScreenState.LEVEL_REWARD: "level_reward_next",
            ScreenState.ACTIVITY_REWARD: "activity_ok",
            ScreenState.ITEM_REWARD: "item_ok",
            ScreenState.ITEM_REWARD_NEXT: "item_next",
            ScreenState.SCORE: "score_next",
        }
        name = names.get(state)
        if name is None:
            return None
        action = self.config["verified_actions"].get(name)
        if not action or not action.get("position"):
            return None
        return tuple(action["position"]), action.get("label", name)

    def configured_action(self, name: str) -> tuple[tuple[float, float], str] | None:
        action = self.config.get("actions", {}).get(name)
        if not action or not action.get("position"):
            return None
        return tuple(action["position"]), action.get("label", name)

    def click_configured(self, name: str) -> bool:
        action = self.configured_action(name)
        if action is None:
            return False
        clicked = self.perform_click(*action)
        if clicked and name == "home_gate_open" and self.navigation_enabled:
            self.gate_selection_required = True
            self.blue_target_world_selected = False
            self.blue_target_duel_opened = False
            self.gate_level_wait_since = None
            self.gate_level_clicked = False
        return clicked

    def perform_click(self, position: Iterable[float], label: str) -> bool:
        if self.hotkeys.quit_requested or self.hotkeys.paused:
            return False
        position = tuple(float(value) for value in position)
        if len(position) != 2 or any(not 0 <= value <= 1 for value in position):
            LOGGER.error("Rejected out-of-window click %s at %s", label, position)
            self.pause_with_diagnostic("out_of_window_click")
            return False
        cooldown = float(self.config["timers"].get("action_cooldown_seconds", 2.0))
        if time.monotonic() - self.last_action_at < cooldown:
            return True
        advances_within_page = label in ("推进对白", "下一个蓝门对手", "下一个主场景")
        context = self.observed_text if advances_within_page else self.last_state.value
        signature = (context, label)
        navigation = label in ("开始决斗", "自动决斗", "切换传送门", "确认角色选择", "打开当前角色", "返回传送门", "进入传送门", "打开HOME传送门", "返回传送门主场景", "切换到HOME固定路人界面") or label.startswith(("选择", "切换角色-"))
        if self.config.get("fast_mode") and navigation and signature == self.last_action_signature and time.monotonic() - self.last_action_at < 8:
            return True
        self.repeated_actions = self.repeated_actions + 1 if signature == self.last_action_signature else 1
        self.last_action_signature = signature
        repeat_limit = int(self.config["timers"].get("max_repeated_actions", 4))
        if self.last_state in (ScreenState.LEVEL_UP_NOTICE, ScreenState.REWARD_ANIMATION, ScreenState.SCORE, ScreenState.ACTIVITY_REWARD, ScreenState.ITEM_REWARD, ScreenState.ITEM_REWARD_NEXT, ScreenState.DIALOG):
            repeat_limit = int(self.config["timers"].get("animation_repeat_limit", 20))
        if self.repeated_actions > repeat_limit:
            self.pause_with_diagnostic("action_did_not_advance")
            return False
        self.input.click(position, label)
        self.last_action_at = time.monotonic()
        self.same_state_count = 0
        self.action_count += 1
        return True

    def perform_command(self, command) -> bool:
        if command.kind == "click":
            return self.perform_click(command.position, command.label)
        if command.kind != "drag" or command.destination is None:
            raise ValueError("Unsupported duel command")
        self.input.drag(command.position, command.destination, command.label)
        self.last_action_at = time.monotonic()
        self.same_state_count = 0
        self.action_count += 1
        return True

    def gate_resources(self, image: Image.Image, gate: dict[str, Any]) -> list[tuple[int, int]] | None:
        rois = gate.get("resource_rois", [])
        if not rois:
            return None
        resources = []
        for roi in rois:
            region = self.grabber.crop_relative(image, roi)
            resource = self.ocr.resource_line(region) if self.config.get("fast_mode") else None
            if resource is None:
                resource = parse_resource(self.ocr.text(region))
            if resource is None:
                return None
            resources.append(resource)
        return resources

    def ensure_reward_multiplier(self, image, text, boxes=None, gate_ready=False):
        settings = self.config.get('reward_multiplier',{})
        if not settings.get('enabled'):
            return False
        if gate_ready:
            # Gate preparation removes the bar; use only this navigation's
            # verified gate value, never a previous task's setting.
            if self.verified_gate_multiplier == (self.active_gate,self.effective_reward_multiplier()):
                return False
            self.pause_with_diagnostic('gate_multiplier_not_verified')
            return True
        bottom = self.ocr.boxes(crop(image,settings['bar_roi']))
        labels = [(points,label) for points,label,score in bottom
                  if score >= .8 and re.search(r'奖励[:：]?\s*[123]倍',str(label))]
        if len(labels) != 1:
            # Gate changes briefly expose the new opponent before this bar.
            # Reobserve without input; never start a duel on missing evidence.
            self.reward_bar_missing_samples += 1
            if self.reward_bar_missing_samples >= 3:
                self.pause_with_diagnostic('reward_multiplier_bar_unreadable')
            return True
        self.reward_bar_missing_samples = 0
        points,label = labels[0]
        current = int(re.search(r'([123])倍',str(label))[1])
        desired = self.effective_reward_multiplier()
        if current == desired:
            LOGGER.info('奖励倍率已核对：%s倍', current)
            self.verified_gate_multiplier = (self.active_gate,desired)
            self.reward_selection = None
            self.reward_selection_attempts = 0
            return False
        if self.reward_selection_attempts >= 3:
            self.pause_with_diagnostic('reward_multiplier_not_applied')
            return True
        points = np.asarray(points).mean(axis=0)
        roi = settings['bar_roi']
        point = (roi[0]+points[0]/image.width,roi[1]+points[1]/image.height)
        if self.perform_click(point,'打开奖励倍率设置'):
            self.reward_selection_attempts += 1
            self.reward_selection = None
        return True

    def effective_reward_multiplier(self):
        if self.cleanup_active and self.pending_wanderer and self.cleanup_reward_override is not None:
            return self.cleanup_reward_override
        if not self.cleanup_active and self.active_gate == 'red' and self.red_reward_override is not None:
            return self.red_reward_override
        return self.config.get('reward_multiplier',{}).get('value')

    def select_reward_multiplier(self,image,boxes):
        desired = self.effective_reward_multiplier()
        if not self.config.get('reward_multiplier',{}).get('enabled') or desired not in (1,2,3):
            self.click_configured('portal_back')
            return
        if self.reward_selection == desired:
            self.click_configured('portal_back')
            return
        if not boxes:
            boxes = self.ocr.boxes(image)
        words = [f'奖励倍率:{desired}倍',f'奖励倍率：{desired}倍']
        point = text_target(boxes,words,[.30,.07,.71,.90],image.size)
        if point is None:
            precise = self.reward_option_boxes(image)
            point = text_target(precise,words,[.30,.07,.71,.90],image.size)
            available = [int(match[1]) for _,label,score in precise if score>=.8
                         for match in [re.search(r'奖励倍率[:：]([123])倍',str(label))] if match]
            if point is None and available and desired not in available:
                lower = [value for value in available if value < desired]
                wanderer = self.cleanup_active and self.pending_wanderer
                red_gate = not self.cleanup_active and self.active_gate == 'red'
                if (wanderer or red_gate) and lower:
                    fallback = max(lower)
                    words = [f'奖励倍率:{fallback}倍', f'奖励倍率：{fallback}倍']
                    fallback_point = text_target(precise, words, [.30,.07,.71,.90], image.size)
                    if fallback_point is not None:
                        if self.perform_click(fallback_point, f'选择奖励倍率{fallback}倍'):
                            if red_gate:
                                self.red_reward_override = fallback
                            else:
                                self.cleanup_reward_override = fallback
                            self.reward_selection = fallback
                            LOGGER.info('%s可选奖励倍率%s，本场使用%s倍，原设定%s倍',
                                        '红门' if red_gate else '路人', available, fallback, desired)
                        return
                LOGGER.warning('此决斗者仅支持奖励倍率%s；要求%s倍，返回HOME后暂停', available, desired)
                self.diagnostic('reward_multiplier_unavailable')
                self.pause_after_home = 'reward_multiplier_unavailable'
                self.request_home_entry('所设奖励倍率不可用')
                return
        if point is None:
            self.pause_with_diagnostic('reward_multiplier_option_unreadable')
            return
        if self.perform_click(point,f'选择奖励倍率{desired}倍'):
            self.reward_selection = desired

    def reward_option_boxes(self, image):
        roi = [.32,.60,.48,.85]
        region = crop(image,roi)
        enlarged = region.resize((520,490))
        scale = np.array([region.width/520,region.height/490])
        offset = np.array([round(image.width*roi[0]),round(image.height*roi[1])])
        return [(np.asarray(points)*scale+offset,label,score)
                for points,label,score in self.ocr.boxes(enlarged)]

    def request_gate(self, kind: str) -> bool:
        gate = self.config.get("gates", {}).get(kind, {})
        if not gate.get("enabled") or not gate.get("position"):
            return False
        self.red_reward_override = None
        self.verified_gate_multiplier = None
        exhausted = self.blue_exhausted_date if kind == "blue" else self.red_exhausted_date
        if exhausted == datetime.now().date().isoformat():
            return False
        if time.monotonic() < self.resource_blocked_until.get(kind, 0):
            return False
        if self.config.get("fast_mode") and self.requested_gate == kind and time.monotonic() - self.last_action_at < 8:
            return True
        self.requested_gate = kind
        return self.click_configured("portal_switch")

    def blue_gate_opponent(self, image, world):
        # The gate detail shows the opponent in the center and in the reward heading.
        roi = [.29, .06, .99, .75]
        matches = set()
        for _, label, confidence in self.ocr.boxes(crop(image, roi)):
            if confidence < .8:
                continue
            name = re.sub(r"\s*(?:等级|等級|LV\.?)\s*[:：]?\s*\d+.*$", "", str(label), flags=re.I)
            verified = verify_character_name(name, world)
            if verified:
                matches.add(verified)
        return matches.pop() if len(matches) == 1 else None

    def find_blue_gate_opponent(self, image, gate):
        target = gate["target"]
        now = time.monotonic()
        name = self.blue_gate_opponent(image, target["world"])
        if name == target["character"]:
            self.blue_target_wait_since = None
            return True
        if name is None or name == self.blue_target_last_opponent:
            if self.blue_target_wait_since is None:
                self.blue_target_wait_since = now
            # One screenshot/OCR pass can take several seconds, and the first
            # frames after paging can still show the previous opponent.
            if now - self.blue_target_wait_since >= 15:
                LOGGER.warning("无法确认蓝门对手或对手未翻页，目标：%s / %s", target["world"], target["character"])
                self.blue_target_wait_since = None
                self.pause_with_diagnostic("blue_gate_opponent_unconfirmed")
            return False
        if self.blue_scans >= gate.get("max_opponents", 40):
            LOGGER.warning("未找到蓝门对手：%s / %s，请检查游戏中是否已开放", target["world"], target["character"])
            self.pause_with_diagnostic("blue_gate_opponent_not_found")
            return False
        if self.click_configured("gate_next_opponent"):
            self.blue_scans += 1
            self.blue_target_last_opponent = name
            self.blue_target_wait_since = now
        return False

    def ensure_gate_challenge_level(self, image, desired):
        reward_heading = self.ocr.text(crop(image, [.71, .055, 1., .15]))
        selected = re.search(r"(?:等级|等級)[:：]?(\d+)的奖励", "".join(reward_heading.split()))
        if selected and int(selected[1]) == desired:
            self.gate_level_wait_since = None
            self.gate_level_clicked = False
            return True

        now = time.monotonic()
        if self.gate_level_wait_since is None:
            self.gate_level_wait_since = now
        if now - self.gate_level_wait_since >= 8:
            LOGGER.warning("无法确认%s门挑战等级 %s，请确认游戏中该等级已开放", self.training_kind, desired)
            self.gate_level_wait_since = None
            self.gate_level_clicked = False
            self.pause_with_diagnostic("gate_challenge_level_unconfirmed")
            return False
        if self.gate_level_clicked:
            return False

        roi = [.30, .49, .71, .77]
        tabs = crop(image, roi)
        labels = [f"{prefix}{colon}{desired}" for prefix in ("等级", "等級")
                  for colon in (":", "：", "")]
        point = text_target(self.ocr.boxes(tabs), labels, [0., 0., 1., 1.], tabs.size)
        if point is not None:
            x = (round(roi[0] * image.width) + point[0] * tabs.width) / image.width
            y = (round(roi[1] * image.height) + point[1] * tabs.height) / image.height
            if self.perform_click((x, y), f"选择挑战等级{desired}"):
                self.gate_level_clicked = True
                self.gate_level_wait_since = now
        return False

    def ready_gate_challenge_level(self, image):
        # The ready screen shows one opponent level in the center. The
        # reward preview on the right may lag behind a gate change.
        text = self.ocr.text(crop(image, [.30, .06, .71, .90]))
        levels = set(re.findall(r"(?:等级|等級)[:：]?(\d+)", "".join(text.split())))
        return int(levels.pop()) if len(levels) == 1 else None

    def choose_gate(self, image: Image.Image, text: str = "") -> bool:
        settings = self.config.get("gates", {})
        if self.navigation_enabled and self.gate_selection_required:
            return self.request_gate(self.training_kind if self.blue_training else settings.get("priority", "blue"))
        kind = self.active_gate if self.navigation_enabled and self.active_gate else ("red" if "活动页面" in text else "blue")
        self.active_gate = kind
        pending_gate = self.requested_gate
        if self.config.get("fast_mode") and pending_gate and kind != pending_gate and time.monotonic() - self.last_action_at < 8:
            return True
        self.requested_gate = None
        if self.blue_training:
            if self.training_gate_waiting():
                return self.click_configured("portal_back")
            if kind != self.training_kind:
                return self.request_gate(self.training_kind)
            gate = settings[self.training_kind]
            target = gate.get("target") if kind == "blue" else None
            if target:
                if not self.blue_target_world_selected:
                    return self.request_gate("blue")
                self.blue_target_duel_opened = False
                if not self.find_blue_gate_opponent(image, gate):
                    return True
            if '钥匙数量不足' in ''.join(text.split()):
                self.blue_scans = 0
                self.block_blue_gate('游戏提示钥匙数量不足')
                return self.click_configured('portal_back')
            challenge_level = gate.get("challenge_level")
            if challenge_level and not self.ensure_gate_challenge_level(image, challenge_level):
                return True
            resources = self.gate_resources(image, gate)
            if resources is None:
                return False
            LOGGER.info("%s门资源 (需要, 持有)：%s", self.training_kind, resources)
            if all(owned >= required for required, owned in resources):
                if self.ensure_reward_multiplier(image,text):
                    return True
                self.blue_scans = 0
                clicked = self.click_configured("gate_duel")
                if clicked:
                    self.pending_cost = tuple(cost for cost, owned in resources)
                if target and clicked:
                    self.blue_target_duel_opened = True
                return clicked
            self.blue_scans = 0
            self.block_blue_gate("传送门资源不足")
            return self.click_configured("portal_back")
        today = datetime.now().date().isoformat()
        desired = settings.get("priority", "blue")
        if desired == "blue" and self.blue_exhausted_date == today:
            desired = "red"
        if desired == "red" and self.red_exhausted_date == today:
            desired = "blue"
        if time.monotonic() < self.resource_blocked_until.get(desired, 0):
            desired = "red" if desired == "blue" else "blue"
        if time.monotonic() < self.resource_blocked_until.get(desired, 0):
            return False
        if desired != kind and settings.get(desired, {}).get("enabled"):
            return self.request_gate(desired)
        gate = settings.get(kind, {})
        if kind == "blue" and self.blue_exhausted_date == today:
            return self.request_gate("red")
        if not gate.get("enabled"):
            return self.request_gate("red" if kind == "blue" else "blue")
        if self.ensure_reward_multiplier(image,text):
            return True
        resources = self.gate_resources(image, gate)
        if resources is None:
            LOGGER.warning("%s resource OCR is missing or ambiguous", kind)
            return False
        LOGGER.info("%s resources (required, owned): %s", kind, resources)
        if all(owned >= required for required, owned in resources):
            self.blue_scans = 0
            return self.click_configured("gate_duel")
        self.resource_blocked_until[kind] = time.monotonic() + float(settings.get("resource_retry_seconds", 600))
        return self.request_gate("red" if kind == "blue" else "blue")

    def should_cleanup_wanderers(self) -> bool:
        feature = self.config.get("features", {}).get("wanderer_cleanup", False)
        cleanup = self.config.get("cleanup", {})
        if not feature or not cleanup.get("enabled") or not (cleanup.get("targets") or cleanup.get("fixed_home")):
            return False
        if self.cleanup_once:
            return not self.cleanup_finished
        interval = float(self.config["timers"].get("wanderer_cleanup_minutes", 30)) * 60
        last = self.progress.data.get("last_cleanup_at")
        return self.cleanup_active or cleanup_due(last, time.time(), interval)

    def cleanup_wanderers(self, image: Image.Image) -> bool:
        if not (self.event_boss and self.pending_wanderer) and not self.should_cleanup_wanderers():
            return False
        cleanup = self.config.get("cleanup", {})
        now = time.monotonic()
        if not self.cleanup_active:
            self.cleanup_started_at = now
            # A one-shot queue row can already have confirmed settlements on resume.
            if not self.cleanup_once:
                self.cleanup_completed_duels = 0
            self.bad_wanderer_positions.clear()
        self.cleanup_active = True
        if now - self.cleanup_started_at > float(cleanup.get("max_seconds", 900)):
            self.pause_with_diagnostic("cleanup_timeout")
            return True
        if self.pending_wanderer:
            if not self.wanderer_result_seen:
                if (cleanup.get('fixed_home') and self.pending_cleanup_kind != 'standard'
                        and now-self.last_action_at >= 10):
                    if self.extra_entry_retries >= 3:
                        self.pause_with_diagnostic('extra_opponent_entry_failed')
                        return True
                    self.extra_entry_retries += 1
                    self.pending_wanderer = None
                    return self.cleanup_fixed_home(image,event_only=bool(self.event_boss))
                if now - self.last_action_at > float(self.config["timers"]["action_timeout_seconds"]):
                    self.pause_with_diagnostic("wanderer_click_did_not_advance")
                return True
            self.cleanup_completed_duels += 1
            self.extra_entry_retries = 0
            self.pending_wanderer = None
            self.wanderer_result_seen = False
            self.active_gate = None
            self.manual_policy.reset()
            if self.event_boss:
                self.cleanup_active = False
                return True
            if self.cleanup_completed_duels >= int(cleanup.get("max_duels", 50)):
                self.pause_with_diagnostic("cleanup_duel_limit")
                return True
        if cleanup.get("fixed_home"):
            return self.cleanup_fixed_home(image)
        scene_image = np.asarray(crop(image, cleanup["scene_marker_roi"]).resize((80, 40)).convert("L"))
        if self.scene_waiting:
            difference = np.abs(scene_image.astype(float) - self.scene_before.astype(float)).mean() / 255
            if difference < float(cleanup.get("scene_change_threshold", 0.04)):
                if now - self.last_action_at > float(self.config["timers"]["action_timeout_seconds"]):
                    self.pause_with_diagnostic("scene_did_not_change")
                return True
            self.scene_waiting = False
            self.cleanup_scene += 1
            self.state_since = now
        if self.cleanup_returning:
            self.progress.data["last_cleanup_at"] = time.time()
            self.progress.save()
            self.cleanup_active = False
            self.cleanup_returning = False
            self.cleanup_scene = 0
            self.cleanup_finished = True
            self.cleanup_idle_until = now + float(cleanup.get("idle_poll_seconds", 5))
            LOGGER.info("路人清理完成，共结算 %s 场", self.cleanup_completed_duels)
            if self.blue_training:
                LOGGER.info("下次路人清理：%s", datetime.fromtimestamp(self.progress.data["last_cleanup_at"] + float(self.config["timers"]["wanderer_cleanup_minutes"]) * 60).isoformat(timespec="seconds"))
            return False
        for target in self.portrait_finder.find(image, cleanup):
            key = (self.cleanup_scene, round(target.position[0] * 100), round(target.position[1] * 100))
            if key not in self.bad_wanderer_positions:
                self.active_gate = None
                clicked = self.perform_click(target.position, f"挑战路人-{target.name}")
                if clicked:
                    self.cleanup_reward_override = None
                    self.pending_wanderer = target.position
                return True
        self.scene_before = scene_image
        self.scene_waiting = True
        self.cleanup_returning = self.cleanup_scene + 1 >= int(cleanup.get("scene_count", 4))
        if not self.click_configured("home_next_scene"):
            self.pause_with_diagnostic("scene_navigation_unconfigured")
        return True

    def cleanup_fixed_home(self, image, targets=None, event_only=False):
        settings = self.config["cleanup"]["fixed_home"]
        home_layout = "WORLD" in self.observed_text.upper() or self.visual_match(image, settings["home_marker"])
        if not home_layout:
            self.fixed_empty_samples = 0
            if "HOME" in self.observed_text.upper():
                self.click_configured("home_layout_toggle")
            elif time.monotonic() - self.state_since > 90:
                self.pause_with_diagnostic("home_layout_unreadable")
            return True
        if targets is None:
            targets = self.portrait_finder.home_targets(image, settings, self.ocr)
        for target in targets:
            if event_only and target.name != 'event':
                continue
            key = (0, round(target.position[0]*100), round(target.position[1]*100))
            if key in self.bad_wanderer_positions:
                continue
            self.fixed_empty_samples = 0
            if self.perform_click(target.position, "挑战对手-HOME固定入口-"+target.name):
                self.pending_cleanup_kind = target.name if target.name in ('event','legendary','vagabond') else 'standard'
                self.cleanup_reward_override = None
                self.pending_wanderer = target.position
            return True
        if event_only:
            self.cleanup_active = False
            return False
        self.fixed_empty_samples += 1
        if self.fixed_empty_samples < settings.get("empty_confirm_samples", 3):
            return True
        self.progress.data["last_cleanup_at"] = time.time()
        self.progress.save()
        self.cleanup_active = False
        self.cleanup_finished = True
        self.fixed_empty_samples = 0
        LOGGER.info("HOME右侧入口连续确认无路人，清理完成，共结算%s场；保持HOME界面", self.cleanup_completed_duels)
        return False

    def select_blue_gate_world(self, image, settings, target):
        point = self.gate_menu_finder.world_position(image, settings, target["world"], self.ocr)
        if point is not None:
            if self.perform_click(point, f"选择{target['world']}蓝门"):
                self.gate_menu_scrolls = self.gate_menu_top_samples = self.blue_scans = 0
                self.gate_menu_before = None
                self.blue_target_scroll_down = False
                self.blue_target_last_opponent = self.blue_target_wait_since = None
                self.active_gate = "blue"
                self.gate_selection_required = False
                self.blue_target_world_selected = True
            return
        roi = settings["search_roi"]
        # Compare the logo column so static menu background cannot hide a small scroll.
        logo_roi = [roi[0] + .055, roi[1], roi[0] + .17, roi[3]]
        region = np.asarray(crop(image, logo_roi).resize((100,160)).convert("L"), dtype=float)
        if self.gate_menu_before is not None and np.abs(region - self.gate_menu_before).mean() / 255 < .015:
            self.gate_menu_top_samples += 1
        else:
            self.gate_menu_top_samples = 0
            self.state_since = time.monotonic()
        if self.gate_menu_top_samples >= 2 and not self.blue_target_scroll_down:
            self.blue_target_scroll_down = True
            self.gate_menu_top_samples = 0
        if self.gate_menu_scrolls >= 2 * settings.get("max_scrolls", 12) or self.gate_menu_top_samples >= 2:
            LOGGER.warning("传送门列表中无法确认 %s 世界", target["world"])
            self.pause_with_diagnostic("blue_gate_world_not_found")
            return
        self.gate_menu_before = region
        self.gate_menu_scrolls += 1
        ticks = max(1, abs(settings.get("scroll_ticks", 8)) // 2)
        self.input.scroll(settings.get("scroll_position", (.6,.7)), -ticks if self.blue_target_scroll_down else ticks,
                          "查找所选蓝门世界")
        self.last_action_at = time.monotonic()
        self.action_count += 1

    def select_gate_by_anchor(self, image, kind):
        settings = self.config["gate_menu"]
        decision, position = self.gate_menu_finder.selection(image, settings, kind)
        if decision == "select":
            self.gate_menu_scrolls = self.gate_menu_top_samples = 0
            self.gate_menu_before = None
            self.active_gate = kind
            self.gate_selection_required = False
            return self.perform_click(position, f"选择{kind}传送门")
        region = np.asarray(crop(image, settings["search_roi"]).resize((120,80)).convert("L"))
        if self.gate_menu_before is not None:
            difference = np.abs(region.astype(float)-self.gate_menu_before.astype(float)).mean()/255
            if difference < .015:
                self.gate_menu_top_samples += 1
            else:
                self.gate_menu_top_samples = 0
        if self.gate_menu_top_samples >= 2:
            if decision == "top" and kind == "red":
                LOGGER.info("经典传送门已处于列表首项，当前没有活动红门")
                if self.blue_training:
                    self.block_blue_gate("当前没有活动传送门")
                return self.click_configured("portal_back")
            self.pause_with_diagnostic("gate_anchor_missing_at_top")
            return False
        if self.gate_menu_scrolls >= settings.get("max_scrolls", 12):
            self.pause_with_diagnostic("gate_anchor_scroll_limit")
            return False
        self.gate_menu_before = region
        self.gate_menu_scrolls += 1
        # The Steam gate list selects a row on drag release. Wheel input
        # moves it without choosing an unrelated series.
        if settings.get("scroll_position"):
            self.input.scroll(settings["scroll_position"], settings.get("scroll_ticks", 8), "向上查找经典传送门图标")
        else:
            self.input.drag(settings["scroll_start"], settings["scroll_end"], "向上查找经典传送门图标")
        self.last_action_at = time.monotonic()
        self.action_count += 1
        return True

    def reject_wanderer(self) -> None:
        if self.pending_wanderer:
            x, y = self.pending_wanderer
            self.bad_wanderer_positions.add((self.cleanup_scene, round(x * 100), round(y * 100)))
        self.pending_wanderer = None
        self.wanderer_result_seen = False
        self.active_gate = None

    def visual_match(self, image: Image.Image, spec: dict[str, Any]) -> bool:
        if not spec.get("reference") or not spec.get("roi"):
            return False
        name = spec["reference"]
        if name not in self.visual_cache:
            with Image.open(ROOT / name) as source:
                self.visual_cache[name] = source.convert("RGB")
        region = self.grabber.crop_relative(image, spec["roi"]).convert("RGB")
        reference = self.grabber.crop_relative(self.visual_cache[name], spec["roi"])
        reference = reference.resize(region.size)
        a = cv2.cvtColor(np.asarray(region), cv2.COLOR_RGB2GRAY)
        b = cv2.cvtColor(np.asarray(reference), cv2.COLOR_RGB2GRAY)
        if float(b.std()) < 5:
            return False
        score = float(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0])
        return score >= float(spec.get("threshold", 0.92))

    def classify(self, image: Image.Image, text: str) -> ScreenState:
        state = classify_text(text)
        if re.match(r'^(?:\[提示\]|【提示】|\[TIPS\])', ''.join(text.split()), re.I):
            return ScreenState.UNKNOWN
        raid_loot_context = (self.event_boss or (self.home_entry_pending and re.search(r'\d+\s*pt', text, re.I)))
        if (raid_loot_context and state == ScreenState.UNKNOWN and '详情' in text and '下一步' in text
                and not any(word in text for word in ('购买', '充值', '支付'))):
            # Rescue treasure boxes fully darken the event background. Only
            # the two inspected loot controls survive OCR on this variant.
            return ScreenState.EVENT_BOSS_PARTICIPANTS
        if state in (ScreenState.REWARD_MULTIPLIER, ScreenState.NETWORK_RETRY, ScreenState.EXIT_CONFIRM):
            return state
        if state == ScreenState.UNKNOWN and self.reward_selection_attempts:
            options = ''.join(str(label) for _,label,score in self.reward_option_boxes(image) if score>=.8)
            if re.search(r'奖励倍率[:：]?[123]倍',options):
                return ScreenState.REWARD_MULTIPLIER
        if state == ScreenState.UNKNOWN and (''.join(text.split()) == '好' or any(word in text for word in ('下一步', '购买', '获得'))):
            # Modal controls must not be reclassified by a background template.
            return state
        menu = self.config.get("gate_menu")
        if state in (ScreenState.UNKNOWN, ScreenState.GATE_LIST) and menu and self.gate_menu_finder.is_menu(image, menu):
            if self.config.get('reward_multiplier',{}).get('enabled'):
                options = ''.join(str(label) for _,label,score in self.reward_option_boxes(image) if score>=.8)
                if re.search(r'奖励倍率[:：]?[123]倍',options):
                    return ScreenState.REWARD_MULTIPLIER
            return ScreenState.GATE_SWITCH
        fixed_home = self.config.get("cleanup", {}).get("fixed_home")
        if state == ScreenState.UNKNOWN and fixed_home and self.visual_match(image, fixed_home["home_marker"]):
            return ScreenState.HOME
        if state == ScreenState.HOME and "切换传送门" in "".join(text.split()):
            state = ScreenState.GATE_LIST
        notice = self.config.get("level_up_notice_marker")
        if state == ScreenState.LEVEL_REWARD and '下一步' not in text and notice and self.visual_match(image, notice):
            return ScreenState.LEVEL_UP_NOTICE
        if state == ScreenState.GATE_LIST:
            if self.visual_match(image, self.config.get("gate_switch_marker", {})):
                return ScreenState.GATE_SWITCH
        return state

    def current_character_level(self, image: Image.Image, state: ScreenState | None = None) -> int | None:
        state = state or self.last_state
        roi = self.config.get("character_level_rois", {}).get(state.value)
        if not roi:
            return None
        crop = self.grabber.crop_relative(image, roi)
        direct = self.ocr.integer_line(crop)
        if isinstance(direct, int) and not isinstance(direct, bool) and 1 <= direct <= 60:
            return direct
        # The common character-page crop includes the label and italic digits.
        # Recognizing it as a single line avoids splitting 11 into extra digits.
        line = self.ocr.single_line(crop)
        if isinstance(line, str):
            match = re.search(r'(?:等级|级)\s*[:：]?\s*(\d{1,2})(?!\d)', line)
            if match and 1 <= int(match[1]) <= 60:
                return int(match[1])
        numbers = self.ocr.integers(crop)
        if len(numbers) != 1:
            return None
        return numbers[0] if 1 <= numbers[0] <= 60 else None

    def current_character(self) -> dict[str, Any] | None:
        if self.config.get('character_scan', {}).get('enabled') and self.confirmed_character:
            return {'name':self.confirmed_character,'enabled':True,
                    'target_level':(self.global_training or self.blue_training or self.red_level_goal or {}).get('target_level',39) or 60}
        return next((c for c in self.config.get("characters", []) if c["name"] == self.confirmed_character), None)

    def observe_character(self, image: Image.Image, state: ScreenState) -> bool | None:
        rois = self.config.get("character_name_rois", {})
        if state.value not in rois:
            return False
        reuse_name = bool(self.config.get('character_scan',{}).get('enabled') and self.global_training
                          and self.pending_character is None and self.training_session.get('active_character'))
        matches = [c for c in self.config.get("characters", []) if not reuse_name and self.config.get("fast_mode") and
                   self.visual_match(image, c.get("identity_markers", {}).get(state.value, {}))]
        text = self.training_session.get('active_character','') if reuse_name else ''
        if len(matches) != 1 and not reuse_name:
            text = self.ocr.text(self.grabber.crop_relative(image, rois[state.value]))
            matches = [c for c in self.config.get("characters", []) if any(
                alias in text for alias in [c["name"], *c.get("ocr_aliases", [])])]
        if len(matches) != 1 and not reuse_name:
            matches = [c for c in self.config.get("characters", []) if
                       self.visual_match(image, c.get("identity_markers", {}).get(state.value, {}))]
        generic = self.config.get('character_scan', {}).get('enabled')
        if len(matches) == 1:
            name = matches[0]['name']
        elif generic:
            name = ''.join(re.findall(r'[\u4e00-\u9fffA-Za-z·]+', text))
            world = self.reward_ledger.active_world if self.reward_ledger else None
            verified = verify_character_name(text, world) or verify_character_name(name, world)
            if verified:
                if name != verified:LOGGER.info('角色名字核对：%s → %s', name, verified)
                name = verified
            else:
                LOGGER.info('角色名字未在资料中确认：%s（保留原识别，不猜测身份）', name)
            if not verified and not 2 <= len(name) <= 24:
                name = self.confirmed_character or '当前角色'
        else:
            return False
        if self.global_training and self.pending_character is None:
            # Tasks share one character until a roster selection is confirmed.
            name = self.training_session.get('active_character') or name
        if self.pending_character and self.pending_character != '__roster__' and self.pending_character != name:
            return False
        if self.red_level_goal and self.goal_character is not None and name != self.goal_character:
            return False
        if (self.blue_training or self.global_training) and self.confirmed_character is not None and self.pending_character is None and name != self.confirmed_character:
            if not generic:
                return False
            # Stylized page titles and settlement text can OCR differently.
            # Generic switching verifies the selected level; the name is display metadata.
            name = self.confirmed_character
        if generic:
            name = verify_character_name(name, self.reward_ledger.active_world if self.reward_ledger else None) or name
        level = self.current_character_level(image, state)
        if level is None:
            return False
        if self.pending_roster_level is not None and level != self.pending_roster_level:
            if not self.selection_recheck_pending:
                return False
            # The interruption may have cancelled a not-yet-confirmed roster
            # choice. Verify the actual character and retry selection normally.
            self.pending_character=None
            self.pending_roster_level=None
            self.pending_reward_id=None
            if self.global_training:
                name=self.training_session.get('active_character') or name
        self.selection_recheck_pending=False
        if self.global_training and self.pending_character is None:
            previous = self.training_session.get('active_confirmed_level', self.training_start_level)
            if previous is not None and level < previous:
                LOGGER.info('等级识别异常下降 %s→%s，等待重新确认', previous, level)
                self.level_candidate = None
                self.level_candidate_samples = 0
                return False
        candidate = ('__level__' if generic else name, level)
        if generic:
            if self.level_candidate != candidate or len(matches) == 1:
                self._level_display_name = name
            name = getattr(self,'_level_display_name',name)
        self.level_candidate_samples = self.level_candidate_samples + 1 if self.level_candidate == candidate else 1
        self.level_candidate = candidate
        if self.level_candidate_samples < int(self.config["timers"].get("level_confirm_samples", 2)):
            return None
        selected_new_character = self.pending_character is not None
        if self.reward_ledger:
            if selected_new_character:
                self.reward_ledger.active_id=self.pending_reward_id
                self.pending_reward_id=None
            self.reward_ledger.confirm_active(level)
        self.confirmed_character = name
        self.pending_character = None
        self.pending_roster_level = None
        self.progress.update_character(name, level)
        if state in (ScreenState.LEVEL_REWARD, ScreenState.CHARACTER_PAGE):
            self.settlement_level_pending = False
        if self.global_training:
            if self.training_start_level is None or selected_new_character or self.training_session.get('active_character') != name:
                self.training_start_level = level
            self.training_session.update(active_character=name, active_start_level=self.training_start_level,
                                         active_confirmed_level=level)
            if selected_new_character and self.switch_origin is not None:
                origin = self.switch_origin
                self.switch_origin = None
                record = dict(origin, to_character=name, to_level=level,
                              verified_at=datetime.now().isoformat(timespec='seconds'))
                self.training_session['switches'].append(record)
                if origin['trained_to_target']:
                    self.training_session['qualified_switches'].append(record)
                LOGGER.info('全局角色切换确认：%s；本次练至目标并切换 %s 次', record,
                            len(self.training_session['qualified_switches']))
                limit = self.global_training.get('test_switch_limit', 0)
                if limit and len(self.training_session['qualified_switches']) >= limit:
                    self.global_training_complete = True
                    self.task_yield_requested = True
        if state in (ScreenState.LEVEL_REWARD, ScreenState.CHARACTER_PAGE) and self.global_training:
            exp_roi = [0.34, 0.529, 0.67, 0.57] if state == ScreenState.LEVEL_REWARD else [0.59, 0.78, 0.69, 0.825]
            exp_text = self.ocr.single_line(self.grabber.crop_relative(image, exp_roi))
            if isinstance(exp_text, str) and re.search(r'\bMAX\b|最高等级|满级', exp_text, re.IGNORECASE):
                maxed = self.progress.data.setdefault('maxed_characters', [])
                if name not in maxed:
                    maxed.append(name)
                    self.progress.save()
        if state in (ScreenState.LEVEL_REWARD, ScreenState.CHARACTER_PAGE) and self.config.get("task_training") and (
                self.blue_training.get("until_max") or level < self.progress.data["levels"].get(name, level) or
                self.config["task_training"].get("target_level", 39) > level):
            # This crop contains the current EXP bar, not the future rewards.
            exp_roi = [0.34, 0.529, 0.67, 0.57] if state == ScreenState.LEVEL_REWARD else [0.59, 0.78, 0.69, 0.825]
            exp_region = self.grabber.crop_relative(image, exp_roi)
            exp_text = self.ocr.single_line(exp_region) if self.config.get("fast_mode") else self.ocr.text(exp_region)
            if not isinstance(exp_text, str):
                exp_text = ""
            if re.search(r"\bMAX\b|最高等级|满级", exp_text, re.IGNORECASE):
                maxed = self.progress.data.setdefault("maxed_characters", [])
                if name not in maxed:
                    maxed.append(name)
                    self.progress.save()
                    LOGGER.info("游戏显示 %s 已满级", name)
        return True

    def character_target_reached(self, image: Image.Image) -> bool:
        if self.global_training:
            name = self.confirmed_character
            level = self.progress.data['levels'].get(name)
            target = self.global_training['target_level']
            return bool(name and level is not None and
                        target_reached(level,target,name in self.progress.data.get('maxed_characters', []),
                                       self.reward_ledger.active_world if self.reward_ledger else None,
                                       self.reward_ledger.rules if self.reward_ledger else None))
        if not self.config.get("features", {}).get("character_switching", False):
            return False
        character = self.current_character()
        if not character:
            return False
        if not character.get("enabled"):
            return True
        return self.progress.completed(character)

    def process_global_training(self, image, state, boxes, now):
        """Shared post-settlement switching for every experience task."""
        if not self.global_training:
            return False
        if self.global_training_complete:
            if state == ScreenState.HOME and not self.home_entry_pending:
                self.task_yielded = True
            elif state in (ScreenState.CHARACTER_PAGE, ScreenState.CHARACTER_SELECT,
                           ScreenState.GATE_LIST, ScreenState.EVENT_BOSS):
                self.request_home_entry('全局角色训练测试完成')
                self.enter_task_home(image, state, boxes, now)
            return state in (ScreenState.HOME, ScreenState.CHARACTER_PAGE, ScreenState.CHARACTER_SELECT,
                             ScreenState.GATE_LIST, ScreenState.EVENT_BOSS)
        reached = self.character_target_reached(image)
        if state == ScreenState.HOME and (reached or self.settlement_level_pending):
            self.click_configured('character_open')
            return True
        if state == ScreenState.CHARACTER_PAGE:
            observed = self.observe_character(image, state)
            if observed is None:
                return True
            if not observed:
                self.wait_for_boss_control('character_identity_or_level_unreadable', now)
                return True
            if self.global_training_complete:
                self.request_home_entry('达到测试切换次数，返回HOME结束')
                return True
            if self.character_target_reached(image):
                if not self.global_training['switch_characters']:
                    self.global_training_complete = True
                    self.task_yield_requested = True
                    self.request_home_entry('当前角色达到全局等级目标')
                    return True
                level = self.progress.data['levels'][self.confirmed_character]
                initial = self.training_start_level if self.training_start_level is not None else level
                target = self.global_training['target_level'] or 60
                self.switch_origin = {'from_character': self.confirmed_character, 'start_level': initial,
                                      'final_level': level, 'target_level': self.global_training['target_level'],
                                      'trained_to_target': initial < target and initial < level}
                self.click_configured('character_switch')
            else:
                self.request_home_entry('全局角色等级确认完成，继续任务')
            return True
        if state == ScreenState.CHARACTER_SELECT:
            if self.pending_character:
                if '确认' in self.observed_text:
                    self.click_configured('character_confirm')
                elif now - self.last_action_at >= 8:
                    self.pause_with_diagnostic('character_confirmation_missing')
            elif not self.select_next_character(image):
                self.pause_with_diagnostic('no_next_character_configured')
            if self.training_finished:
                self.global_training_complete = True
                self.request_home_entry('所有角色已达到全局目标')
            return True
        if state in (ScreenState.EVENT_BOSS, ScreenState.GATE_LIST, ScreenState.GATE_SWITCH,
                     ScreenState.GATE_DETAIL, ScreenState.DUEL_READY, ScreenState.REWARD_MULTIPLIER) and (reached or self.settlement_level_pending):
            self.request_home_entry('结算后确认等级并切换角色')
            self.enter_task_home(image, state, boxes, now)
            return True
        return False

    def select_next_character(self, image: Image.Image) -> bool:
        if self.config.get('character_scan', {}).get('enabled'):
            return self.select_generic_character(image)
        if self.blue_training:
            return self.select_training_character(image)
        characters = self.config.get("characters", [])
        for character in characters:
            if not character.get("enabled") or not character.get("selection_verified"):
                continue
            if self.progress.completed(character) or not character.get("select_position"):
                continue
            if not self.visual_match(image, character.get("portrait", {})):
                continue
            level_roi = character.get("roster_level_roi")
            if not level_roi:
                continue
            values = self.ocr.integers(self.grabber.crop_relative(image, level_roi))
            if len(values) != 1 or not 1 <= values[0] <= 60:
                continue
            self.progress.data["levels"][character["name"]] = values[0]
            self.progress.save()
            if self.progress.completed(character):
                continue
            self.pending_character = character["name"]
            self.confirmed_character = None
            return self.perform_click(character["select_position"], f"切换角色-{character['name']}")
        return False

    def select_generic_character(self, image):
        settings = self.config['character_scan']
        rows = self.read_roster(image)
        signature = tuple((round(row['position'][0]/.02),round(row['position'][1]/.02),row['level'],row['selected']) for row in rows)
        self.roster_candidate_samples = self.roster_candidate_samples+1 if signature == self.roster_candidate else 1
        self.roster_candidate = signature
        if self.roster_candidate_samples < int(self.config['timers'].get('level_confirm_samples',2)):
            return True
        if not rows:
            self.pause_with_diagnostic('roster_levels_unreadable')
            return True
        if self.generic_roster_scrolls == 0:
            selected = [i for i,row in enumerate(rows) if row['selected']]
            if len(selected) != 1:
                self.pause_with_diagnostic('roster_current_selection_unreadable')
                return True
            rows = rows[selected[0]+1:]
        target = (self.global_training or self.blue_training or {}).get('target_level',39) or 60
        until_max = (self.global_training is not None and self.global_training['target_level'] == 0) or (self.blue_training or {}).get('until_max',False)
        for row in rows:
            if row['selected'] or row['key'] in self.generic_roster_seen:
                continue
            self.generic_roster_seen.add(row['key'])
            record=self.reward_ledger.match(row) if self.reward_ledger else None
            world=record['world'] if record else None
            if target_reached(row['level'],0 if until_max else target,row['maxed'],world,
                              self.reward_ledger.rules if self.reward_ledger else None):
                continue
            if self.perform_click(row['position'],f"切换角色-列表下一位({row['level']}级)"):
                self.pending_character = '__roster__'
                self.pending_roster_level = row['level']
                self.pending_reward_id=record['id'] if record else None
                self.confirmed_character = None
                self.level_candidate = self.roster_candidate = None
                self.level_candidate_samples = self.roster_candidate_samples = 0
                self.generic_roster_seen.clear()
                self.generic_roster_scrolls = 0
                self.generic_roster_last_page = None
                self.generic_roster_wrapped = False
                return True
            return False
        page = np.asarray(crop(image,settings['roster_roi']).convert('L').resize((80,120)))
        same_page = (self.generic_roster_last_page is not None and
                     np.abs(page.astype(float)-self.generic_roster_last_page.astype(float)).mean()/255 < .018)
        if same_page:
            if self.generic_roster_wrapped:
                self.training_finished = True
                LOGGER.info('已扫描完整角色列表，没有未达标角色')
                return True
            self.generic_roster_wrapped = True
            ticks = 100
        else:
            ticks = -int(settings.get('scroll_ticks',3))
        if self.generic_roster_scrolls >= int(settings.get('max_scrolls',60)):
            self.pause_with_diagnostic('roster_scan_limit')
            return True
        self.generic_roster_last_page = page
        self.input.scroll(settings['scroll_position'],ticks,'扫描下一页角色等级' if ticks<0 else '角色列表回到顶部')
        self.generic_roster_scrolls += 1
        self.last_action_at = time.monotonic()
        self.roster_candidate_samples = 0
        return True

    def select_training_character(self, image: Image.Image) -> bool:
        characters = [c for c in self.config["characters"] if c.get("enabled")]
        rows = []
        for character in characters:
            if not self.visual_match(image, character.get("portrait", {})):
                continue
            values = self.ocr.integers(self.grabber.crop_relative(image, character["roster_level_roi"]))
            if len(values) != 1 or not 1 <= values[0] <= 60:
                continue
            rows.append((character["name"], values[0]))
        signature = tuple(rows)
        self.roster_candidate_samples = self.roster_candidate_samples + 1 if self.roster_candidate == signature else 1
        self.roster_candidate = signature
        if self.roster_candidate_samples < int(self.config["timers"].get("level_confirm_samples", 2)):
            return True
        self.progress.data["levels"].update(dict(rows))
        self.progress.save()
        current = self.confirmed_character or self.progress.data.get("current_character")
        names = [c["name"] for c in characters]
        start = names.index(current) + 1 if current in names else 0
        ordered = characters[start:] + characters[:start]
        levels = dict(rows)
        for character in ordered:
            name = character["name"]
            if name == current or name not in levels or self.progress.completed(character):
                continue
            if not character.get("selection_verified"):
                self.pause_with_diagnostic("next_character_selection_not_verified")
                return True
            if self.perform_click(character["select_position"], f"切换角色-{name}"):
                self.pending_character = name
                self.confirmed_character = None
                self.level_candidate = None
                self.level_candidate_samples = 0
                self.roster_candidate = None
                self.roster_candidate_samples = 0
                return True
            return False
        if len(rows) == len(characters) and all(self.progress.completed(c) for c in characters):
            self.training_finished = True
            LOGGER.info("本次配置的角色均已达到 %s 级，结束蓝门训练", self.blue_training["target_level"])
            return True
        return False

    def manual_frame(self, image: Image.Image, text: str, boxes: list) -> DuelFrame:
        profile = self.config["deck"]["manual_profile"]
        turn_text = self.ocr.text(crop(image, profile["turn_roi"]))
        turn_match = re.search(r"(?:回合|TURN)[:：]?(\d+)", "".join(turn_text.split()), re.IGNORECASE)
        phase = "battle" if any(word in turn_text for word in ("战斗阶段", "BATTLE")) else "main" if any(word in turn_text for word in ("主要阶段", "MAIN")) else "unknown"
        own_turn = any(word in turn_text for word in profile.get("own_turn_keywords", ["你的回合", "我方回合"]))
        own, enemy, empty_own_zones = [], [], []
        enemy_empty = True
        for side, slots in (("own", profile["own_slots"]), ("enemy", profile["enemy_slots"])):
            for slot in slots:
                if self.visual_match(image, slot["empty_marker"]):
                    if side == "own":
                        empty_own_zones.append(tuple(slot["position"]))
                    continue
                if side == "enemy":
                    enemy_empty = False
                if not self.visual_match(image, slot["occupied_marker"]):
                    continue
                value = self.ocr.integer_line(crop(image, slot["value_roi"])) if slot.get("value_roi") else None
                # ATK/DEF can exceed two digits, unlike character levels.
                if value is None and slot.get("value_roi"):
                    numbers = self.ocr.integers(crop(image, slot["value_roi"]))
                    value = numbers[0] if len(numbers) == 1 and 0 <= numbers[0] <= 99999 else None
                if side == "own":
                    own.append({"id": slot["id"], "position": slot["position"], "attack": value,
                                "can_attack": self.visual_match(image, slot.get("can_attack_marker", {}))})
                else:
                    attack = self.visual_match(image, slot.get("attack_position_marker", {}))
                    defense = self.visual_match(image, slot.get("defense_position_marker", {}))
                    enemy.append({"id": slot["id"], "position": slot["position"], "value": value,
                                  "position_mode": "attack" if attack and not defense else "defense" if defense and not attack else "unknown"})
        info = self.ocr.lines(crop(image, profile["card_info_roi"]))
        name, kind, level = selected_card(info)
        if level is None and kind == "monster":
            level = self.ocr.integer_line(crop(image, profile["selected_level_roi"]))
        hand = []
        for slot in profile.get("hand_slots", []):
            if self.visual_match(image, slot["occupied_marker"]):
                hand.append(tuple(slot["position"]))
        return DuelFrame(text, boxes, image.size, own_turn and turn_match is not None, phase,
                         turn_match[1] if turn_match else "unknown", hand, own, enemy, enemy_empty,
                         name, kind, level, empty_own_zones)

    def run_duel_policy(self, text: str, image: Image.Image | None = None, boxes: list | None = None) -> bool:
        """Execute only explicitly configured OCR-gated actions during a duel."""
        compact = "".join(text.split())
        if not self.config.get("deck", {}).get("enabled"):
            return False
        if self.manual_in_use:
            if image is None:
                return False
            if self.config['deck']['manual_profile'].get('click_layout'):
                command=self.click_policy.next(image,boxes or [],self.ocr,top=getattr(self,'_manual_hud_text',None))
                LOGGER.info('手动出牌: 回合%s 阶段%s 动作%s',self.click_policy.turn,self.click_policy.stage,command.label if command else '等待')
                if command:
                    result=self.perform_command(command)
                    time.sleep(1.2)
                    return result
                return True
            frame = self.manual_frame(image, text, boxes or [])
            command = self.manual_policy.next(frame)
            if command is not None:
                return self.perform_command(command)
            return True
        for action in self.config.get("deck", {}).get("actions", []):
            keywords = action.get("when_any", [])
            if not keywords or not any(keyword in compact for keyword in keywords):
                continue
            position = action.get("position")
            if not position:
                continue
            if action.get("when_all") and not all(word in compact for word in action["when_all"]):
                continue
            if any(word in compact for word in action.get("unless_any", [])):
                continue
            return self.perform_click(position, action.get("label", "决斗动作"))
        return False

    def diagnostic(self, label: str) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        folder = self.config["screenshots"]["diagnostics_directory"]
        path = self.grabber.save(f"{folder}/{stamp}_{label}.png")
        LOGGER.warning("诊断截图: %s", path)

    def observe(self) -> tuple[ScreenState, str]:
        image = self.grabber.grab()
        text = self.ocr.text(image)
        return self.classify(image, text), text

    def pause_with_diagnostic(self, label: str) -> None:
        recoverable = {"unknown_state", "state_timeout", "action_did_not_advance",
                       "boss_navigation_diverged",
                       "boss_participants_next_unreadable", "boss_rescue_button_unreadable",
                       "boss_auto_duel_unreadable", "boss_free_rescue_unconfirmed",
                       "wanderer_click_did_not_advance", "scene_did_not_change",
                       "goal_gate_type_unconfirmed", "roster_current_selection_unreadable", "roster_scan_limit"}
        if self.navigation_enabled and label in recoverable and not self.recovering_home:
            limit = int(self.config.get("navigation", {}).get("max_recovery_attempts", 2))
            if self.recovery_attempts < limit:
                self.recovery_attempts += 1
                try:
                    self.diagnostic(label)
                except Exception:
                    LOGGER.exception("Diagnostic capture failed")
                self.recovering_home = True
                self.request_home_entry(f"任务卡住({label})，第{self.recovery_attempts}次恢复", interrupted=True)
                self.state_since = time.monotonic()
                return
        self.pause_reason = label
        self.hotkeys.paused = True
        try:
            self.diagnostic(label)
        except Exception:
            LOGGER.exception("Diagnostic capture failed")
        from hotkey_settings import load as load_shortcuts
        keys=load_shortcuts(ROOT)
        LOGGER.error('页面未验证，已暂停。请手动检查游戏并按 %s 恢复，%s 退出。',keys['toggle'],keys['stop'])

    def process_once(self) -> None:
        if hasattr(self.ocr,'begin_frame'):self.ocr.begin_frame()
        if not self.game.is_valid(self.config["window"]["title_contains"]):
            raise RuntimeError("游戏窗口已关闭或标题发生变化")
        settings = self.config["window"]
        if settings.get('client_layout'):
            profile = prepare_game_window(self.game, settings,
                                          resize=not self.dry_run and settings.get('auto_resize', True))
            width, height = profile['client_size_physical']
            if abs(width/height - 16/9) > .003:
                raise RuntimeError('游戏内容区不是16:9，请启用自动适配或设置16:9窗口模式')
            signature = (tuple(profile['monitor_rect']), tuple(profile['dpi']), width, height)
            if signature != self._display_signature:
                previous = self._display_signature
                self._display_signature = signature
                self.display_profile = profile
                LOGGER.info('显示适配：分辨率%s，缩放%s%%，游戏内容区%s×%s%s',
                            profile['resolution'], profile['scale_percent'], width, height,
                            '（小屏幕等比例适配）' if profile['small_screen_fallback'] else '')
                if not self.dry_run:
                    path = ROOT / 'diagnostics' / 'display_profile.json'
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding='utf-8')
                if previous is not None and self.navigation_enabled:
                    self.request_home_entry('显示器或窗口尺寸变化', interrupted=True)
        else:
            width, height = self.game.size
            calibrated = settings.get('calibrated_size')
            if calibrated and (width, height) != tuple(calibrated):
                raise RuntimeError(f"Window size changed: {width}x{height}; recalibration required")
        if width < settings["min_width"] or height < settings["min_height"]:
            raise RuntimeError("Game window is too small")
        # Start from the verified PvE entry while the engine initializes, before
        # slow full-screen OCR lets the battle advance before the first write.
        image = self.grabber.grab()
        width, height = image.size  # OCR offsets belong to the canonical image.
        captured_at = time.monotonic()
        self._manual_hud_text = None
        if self.manual_in_use and self.config.get('deck',{}).get('manual_profile',{}).get('click_layout'):
            profile=self.config['deck']['manual_profile']
            top=self.ocr.text(crop(image,profile['turn_roi']))
            if re.search(r'回合\s*\d+',top) and any(word in top for word in ('你','对手')) and '步骤' in top:
                self._manual_hud_text=top
                roi=([.60,.44,.711,.76] if self.click_policy.stage=='phase_menu'
                     else [.30,.69,.711,.85] if self.click_policy.stage in ('scan','inspect','summon_wait','equip_wait')
                     else [.30,.54,.711,.96])
                offset=np.array([round(width*roi[0]),round(height*roi[1])])
                boxes=[(np.asarray(points)+offset,text,score) for points,text,score in self.ocr.boxes(crop(image,roi))]
                self.process_frame(image,top+''.join(str(b[1]) for b in boxes),boxes,captured_at=captured_at)
                return
        fast_text = self.fast_screen_text(image)
        if fast_text is not None:
            self.process_frame(image, fast_text)
            return
        boxes = self.screen_boxes(image)
        text = "".join(str(item[1]) for item in boxes)
        waiting_for_auto = self.auto_duel_started_at is not None and classify_text(text) in (
            ScreenState.UNKNOWN, ScreenState.DUEL_RUNNING, ScreenState.DUEL_READY)
        if self.event_boss and time.monotonic() - captured_at > 1 and not waiting_for_auto:
            latest = self.grabber.grab()
            # Effects outside actionable text do not invalidate a page. If a
            # control changes, read the new frame once and let the state machine
            # advance or time out; never discard endlessly on animated pixels.
            controls = {'决斗', '特殊救援', '特殊救援决斗', '救援决斗', '自动决斗', '下一步', '好', '关闭', '前往活动页面', 'HOME', 'WORLD'}
            changed = False
            for points, label, score in boxes:
                if ''.join(str(label).split()).upper() not in controls or float(score) < .65:
                    continue
                points = np.asarray(points)
                x0, y0 = np.floor(points.min(axis=0)).astype(int)
                x1, y1 = np.ceil(points.max(axis=0)).astype(int)
                bounds = (max(0,x0), max(0,y0), min(width,x1+1), min(height,y1+1))
                if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
                    continue
                before = np.asarray(image.crop(bounds), dtype=np.int16)
                after = np.asarray(latest.crop(bounds), dtype=np.int16)
                if before.size and np.abs(before-after).mean() > 16:
                    changed = True
                    break
            if changed:
                image = latest
                boxes = self.screen_boxes(image)
                text = ''.join(str(item[1]) for item in boxes)
                LOGGER.info('活动主要按钮变化，使用新画面继续判断')
        self.process_frame(image, text, boxes, captured_at=captured_at)

    def screen_boxes(self, image):
        settings = self.config['window']
        width, height = image.size
        roi = settings.get("observation_roi")
        audit=getattr(self,'roster_audit',None)
        if audit and audit.phase not in ('navigate','return'):
            roi=[.29,.145,.71,.95]
        source = crop(image, roi) if roi else image
        scale = float(settings.get("ocr_scale", 1.0))
        if scale != 1.0:
            source = source.resize((round(source.width * scale), round(source.height * scale)))
        boxes = self.ocr.boxes(source)
        if scale != 1.0:
            boxes = [(np.asarray(points) / scale, text, score) for points, text, score in boxes]
        if roi:
            offset = np.array([round(width * roi[0]), round(height * roi[1])])
            boxes = [(np.asarray(points) + offset, text, score) for points, text, score in boxes]
        for extra_roi in ([] if audit and audit.phase not in ('navigate','return') else settings.get("supplemental_rois", [])):
            offset = np.array([round(width * extra_roi[0]), round(height * extra_roi[1])])
            boxes.extend((np.asarray(points) + offset, text, score)
                         for points, text, score in self.ocr.boxes(crop(image, extra_roi)))
        return boxes

    def fast_screen_text(self, image: Image.Image) -> str | None:
        """Only calibrated non-purchasing continue controls bypass full OCR."""
        if not self.config.get("fast_mode"):
            return None
        if self.visual_match(image, self.config.get("level_up_notice_marker", {})):
            return "角色升级奖励 升级"
        for marker in self.config.get("fast_screen_markers", []):
            if all(self.visual_match(image, {"reference": marker["reference"], "roi": roi,
                      "threshold": marker.get("threshold", 0.96)}) for roi in marker["rois"]):
                return marker["text"]
        return None

    def arm_pve_memory_win(self, now):
        self.owned_duel_active = True
        if self.config.get('pve_memory_win', False):
            self.pve_win_session.arm(self.config.get('_pve_task_kind'), now)

    def owns_current_result(self):
        # Settling a battle that predates this task must not consume the new
        # blue/red/cleanup task's duel quota.
        return ((not self.navigation_enabled or not self.home_entry_pending
                 or getattr(self, 'owned_duel_active', False))
                and (not self.event_boss or self.boss_rescue_pending or bool(self.pending_wanderer)))

    def process_pve_memory_win(self, state, text, now):
        if self.config.get('_continuous_memory'):
            return  # The queue's one shared worker owns all memory writes.
        if not self.config.get('pve_memory_win', False):
            return
        session = self.pve_win_session
        session.score10000 = self.config.get('pve_score_10000', False)
        session.assessment_profile=self.config.get('custom_assessment')
        session.victory_mode='normal'  # HP1 turn workflow is manual independent PvE only.
        upper = text.upper()
        loading_tip = re.match(r'^(?:\[提示\]|【提示】|\[TIPS\])', upper)
        raid_explanation = (state in (ScreenState.UNKNOWN, ScreenState.DUEL_READY)
                            and self.config.get('event_boss')
                            and ('RAIDDUEL' in upper or '副本头目' in text))
        if not loading_tip and not raid_explanation and any(word in upper for word in ('PVP', '排名决斗', '决斗房间', '匹配中', '休闲决斗', '好友决斗')):
            session.reset()
            return
        if state == ScreenState.RESULT:
            result = session.finish(any(word in text for word in ('你赢了', '你赢子')))
            if result:
                LOGGER.info('PvE快速胜利结果：%s；清零%s次',
                            '胜利画面已确认' if result['status'] == 'confirmed' else '未确认胜利', result['attempts'])
            return
        if state != ScreenState.DUEL_RUNNING:
            if state not in (ScreenState.DUEL_READY, ScreenState.UNKNOWN):
                session.reset()
            return
        try:
            result = session.attempt(self.game.hwnd, self.config.get('_pve_task_kind'), now,
                                     dry_run=self.dry_run,
                                     blocked=self.hotkeys.paused or self.hotkeys.quit_requested)
            if result and result.get('score10000'):
                LOGGER.info('PvE一万评分统计已写入；等待评分页和奖励确认')
            if result and result['status'] == 'written':
                LOGGER.info('PvE快速胜利已写入（第%s次）：对手LP %s → 0；己方LP %s；尚待胜利画面确认',
                            result['attempt'], result['opponent_lp_before'], result['own_lp'])
            elif result:
                LOGGER.warning('PvE快速胜利未获判胜确认，当前场恢复普通自动决斗（已清零%s次）', result['attempts'])
        except UnsupportedEngineVersion as error:
            self.config['pve_memory_win'] = False
            self.config['pve_score_10000'] = False
            self.memory_feature_warning = '秒杀/高分与当前游戏版本不兼容，本轮使用普通自动决斗'
            session.reset()
            LOGGER.warning('%s：%s', self.memory_feature_warning, error)
        except (OSError, RuntimeError) as error:
            LOGGER.error('PvE快速胜利已禁用：%s', error)
            self.pause_with_diagnostic('pve_memory_win_unavailable')

    def process_frame(self, image: Image.Image, text: str, boxes: list | None = None, captured_at: float | None = None) -> None:
        self._frame_boxes=boxes
        self._frame_image=image
        state = self.classify(image, text)
        compact = "".join(text.split())
        now = time.monotonic() if captured_at is None else captured_at
        self.process_pve_memory_win(state, compact, now)
        if self.hotkeys.paused or self.hotkeys.quit_requested:
            return
        if self.pending_wanderer and self.pending_cleanup_kind != 'standard':
            if '查看对手的卡组' in compact and '取消' in compact:
                point = text_target(boxes or [],['取消'],[.3,.4,.71,.96],image.size,.65)
                if point:
                    self.perform_click(point,'关闭对手卡组提示')
                return
            if state in (ScreenState.UNKNOWN, ScreenState.HOME, ScreenState.DIALOG):
                panel = np.asarray(crop(image,[.31,.83,.67,.949]).convert('L'))
                arrow = np.asarray(crop(image,[.68,.934,.698,.978]).convert('L'))
                if (panel>235).mean()>.74 and (arrow<70).mean()>.045 and (arrow>235).mean()>.52:
                    state=ScreenState.DIALOG
            if self.pending_cleanup_kind=='event' and self.wanderer_result_seen:
                if '已领取物品' in compact and '礼盒' in compact:
                    point=text_target(boxes or [],['好'],[.39,.49,.61,.86],image.size,.65)
                    if point and self.perform_click(point,'领取活动奖励') and self.metrics:
                        self.metrics.gift(compact)
                    return
                if 'POWER' in compact.upper() and '下一步' in compact:
                    point=text_target(boxes or [],['下一步'],[.4,.87,.6,.99],image.size,.65)
                    if point:self.perform_click(point,'活动进度-下一步')
                    return
        if state == ScreenState.LOGIN_NOTICE:
            self.last_state = state
            self.unknown_since = None
            if not self.home_entry_pending:
                self.request_home_entry('关闭重入游戏后的通知页', interrupted=True)
            self.home_entry_started_at = now
            self.title_reentry_started_at = None
            self.perform_click((.312, .945), '登录通知-返回游戏')
            return
        if state == ScreenState.TITLE_SCREEN:
            if self.title_reentry_started_at is None:
                self.title_reentry_started_at = now
                self.title_reentry_attempts = 0
                self.title_reentry_retry_at = 0
                self.request_home_entry('异常返回标题页，重新进入游戏', interrupted=True)
                self.auto_duel_started_at = self.manual_started_at = None
                self.boss_rescue_pending = False
            self.last_state = state
            self.unknown_since = None
            self.home_entry_started_at = now
            recovery = self.config.get('recovery', {'enabled': True, 'attempts': 3})
            if not recovery['enabled']:
                self.pause_with_diagnostic('recovery_disabled')
                return
            if now-self.title_reentry_started_at > 180 or (self.title_reentry_attempts >= recovery['attempts'] and now >= self.title_reentry_retry_at):
                self.pause_with_diagnostic('title_reentry_timeout')
            elif now >= self.title_reentry_retry_at:
                point = text_target(boxes or [], ['开始游戏', '开始游戏！', '开始游戏!'], [.34,.52,.67,.76], image.size, min_confidence=.65)
                if point is not None:
                    self.last_action_signature = None
                    self.repeated_actions = 0
                    if self.perform_click(point, '标题页-开始游戏'):
                        self.title_reentry_attempts += 1
                        self.title_reentry_retry_at = now+15
            return
        if self.title_reentry_started_at is not None:
            if state == ScreenState.UNKNOWN:
                if now-self.title_reentry_started_at > 180:
                    self.pause_with_diagnostic('title_reentry_timeout')
                return
            if state != ScreenState.NETWORK_RETRY:
                self.title_reentry_started_at = None
                self.home_entry_started_at = now
                self.state_since = now
                LOGGER.info('已离开标题页，确认HOME后继续原任务')
        # Exit confirmation is modal: never process background HOME/boss text.
        if state == ScreenState.EXIT_CONFIRM:
            self.unknown_since = None
            if now-self.last_action_at >= 2:
                point = text_target(boxes or [], ['取消'], [0,0,1,1], image.size, min_confidence=.6)
                if point:
                    self.perform_click(point, '取消退出游戏')
                    if self.navigation_enabled and not self.home_entry_pending:
                        self.request_home_entry('取消退出后恢复任务', interrupted=True)
                else:
                    self.pause_with_diagnostic('exit_cancel_unreadable')
            return
        audit_page = bool(state == ScreenState.UNKNOWN and self.roster_audit and
                          not self.home_entry_pending and
                          self.roster_audit.owns_unknown_page(self,image,boxes,compact))
        if state != ScreenState.UNKNOWN or audit_page:
            self.unknown_since = None
        elif self.navigation_enabled and self.auto_duel_started_at is None and not self.manual_in_use:
            if self.unknown_since is None:
                self.unknown_since = now
            if now-self.unknown_since >= 10:
                if not self.config.get('recovery', {}).get('enabled', True):
                    self.pause_with_diagnostic('recovery_disabled')
                    return
                if not self.escape_recovery_active:
                    self.request_home_entry('未识别页面持续10秒，使用Esc恢复', interrupted=True)
                    self.escape_recovery_active = True
                    self.escape_attempts = 0
                if now-self.home_entry_started_at > 120 or self.escape_attempts >= 10:
                    self.pause_with_diagnostic('home_return_failed')
                    return
                if now-self.last_action_at >= 2:
                    self.input.escape()
                    self.last_action_at = now
                    self.escape_attempts += 1
                    self.action_count += 1
                return
        if state==ScreenState.NETWORK_RETRY:
            self.observed_text=compact
            self.handle_network_retry(image,boxes,now)
            return
        # Loading/black frames are not proof that the network has recovered.
        if state!=ScreenState.UNKNOWN:self.finish_network_recovery(now)
        if compact != self.observed_text and state in (ScreenState.DIALOG, ScreenState.GATE_LIST):
            self.state_since = now
        self.observed_text = compact
        LOGGER.info("识别页面: %s; OCR: %s", state.value, text[:180])
        if state == ScreenState.MAINTENANCE:
            self.pause_with_diagnostic('game_maintenance')
            return
        if state == ScreenState.ACTIVITY_NOTICE:
            if self.event_boss and not self.task_level_check_pending and not self.home_entry_pending and not self.task_yield_requested:
                point = text_target(boxes or [], ['前往活动页面'], [.30,.45,.71,.90], image.size, min_confidence=.65)
                if point:
                    self.reset_boss_scan()
                    self.boss_wait_until = 0
                    self.perform_click(point, '前往自己的活动boss页面')
                    return
            point = text_target(boxes or [],['关闭'],[.35,.55,.51,.76],image.size)
            if point:
                self.perform_click(point,'关闭首领出现通知')
            else:
                self.pause_with_diagnostic('activity_notice_close_unreadable')
            return
        if state == self.last_state:
            self.same_state_count += 1
        else:
            self.last_state = state
            self.same_state_count = 1
            self.state_since = now
            self.level_candidate = None
            self.level_candidate_samples = 0
            self.roster_candidate = None
            self.roster_candidate_samples = 0
        if (state == ScreenState.HOME and not self.home_entry_pending and not self.roster_audit
                and not self.task_yield_requested
                and (self.auto_duel_started_at is not None or self.boss_rescue_pending
                     or self.manual_started_at is not None)):
            self.request_home_entry('战斗入口被打断后返回HOME，继续当前任务', interrupted=True)
        if self.roster_audit and not self.home_entry_pending:
            if now-self.last_action_at>=float(self.config['timers'].get('action_cooldown_seconds',2)):
                self.roster_audit.handle(self,image,state,boxes,now)
            return
        if self.auto_duel_started_at is not None and state in (ScreenState.UNKNOWN, ScreenState.DUEL_RUNNING):
            if now - self.auto_duel_started_at > float(self.config["timers"].get("duel_timeout_seconds", 600)):
                self.pause_with_diagnostic("duel_timeout")
            return
        if state == ScreenState.UNKNOWN:
            # An observed settlement may lose its title during animation. Its
            # unique bottom continue button is sufficient within this short
            # settlement context; unfamiliar pages still use bounded recovery.
            previous = self.last_action_signature
            settlement = {
                '决斗评价-下一步': ScreenState.SCORE,
                '活动物品-下一步': ScreenState.ITEM_REWARD_NEXT,
                '活动积分-好': ScreenState.ACTIVITY_REWARD,
                '活动物品-好': ScreenState.ITEM_REWARD,
            }
            previous_label = previous[1] if previous else None
            if (previous_label in settlement and now - self.last_action_at < 12
                    and not any(word in compact for word in ('购买', '消费', '商店', '倍', '传送门', '角色', '救援', '决斗', '确认'))):
                word = '下一步' if previous_label.endswith('下一步') else '好'
                point = text_target(boxes or [], [word], [.35,.82,.67,.99], image.size, min_confidence=.65)
                if point:
                    self.last_state = settlement[previous_label]
                    self.perform_click(point, previous_label)
                    return
            if (not any(word in compact for word in ('购买', '消费', '商店', '倍', '传送门', '角色', '救援', '决斗', '确认'))
                    and self.config.get("fast_mode") and self.last_action_signature and self.last_action_signature[1] in (
                    "决斗评价-下一步", "活动物品-下一步", "活动积分-好", "活动物品-好", "跳过奖励动画") and self.visual_match(image, self.config.get("reward_animation_marker", {}))):
                self.last_state = ScreenState.REWARD_ANIMATION
                self.click_configured("reward_animation_skip")
                return
            if self.home_entry_pending:
                if now - self.last_action_at >= float(self.config["timers"].get("action_cooldown_seconds", 2)):
                    self.enter_task_home(image, state, boxes, now)
                return
            if now - self.state_since >= float(self.config["timers"]["action_timeout_seconds"]):
                self.pause_with_diagnostic("unknown_state")
            return
        required_samples = int(self.config["timers"].get("state_confirm_samples", 2))
        if self.same_state_count < required_samples:
            return
        if now - self.last_action_at < float(self.config["timers"].get("action_cooldown_seconds", 2)):
            return
        # Loading can leave the source page visible with incomplete text. Do
        # not re-read character identity or toggle the HOME gate tab again.
        if (self.last_action_signature and self.last_action_signature[0] == state.value
                and state in (ScreenState.HOME, ScreenState.CHARACTER_PAGE)
                and self.last_action_signature[1] in ("打开当前角色", "返回传送门", "打开HOME传送门", "返回传送门主场景", "切换到HOME固定路人界面")
                and now - self.last_action_at < 15):
            return
        if self.navigation_enabled:
            if state == ScreenState.HOME and not self.home_entry_pending and not self.is_new_home(image):
                self.request_home_entry("任务返回旧UI")
            if self.enter_task_home(image, state, boxes, now):
                return
        if self.check_task_level(image, state, now):
            return
        if (self.task_yield_requested and state==ScreenState.HOME and not self.settlement_level_pending
                and self.training_kind != 'cleanup'):
            self.task_yielded=True
            return
        if self.process_global_training(image, state, boxes, now):
            return
        if self.process_event_boss(image, state, boxes, now):
            return
        if self.config.get("task_training") and self.training_kind != "cleanup" and state in (ScreenState.HOME, ScreenState.GATE_LIST):
            if self.character_target_reached(image) and not self.blue_training.get("switch_characters", True):
                self.training_finished = True
                return
            if self.task_yield_requested and not self.character_target_reached(image):
                if self.navigation_enabled and state != ScreenState.HOME:
                    self.request_home_entry("切换任务")
                    self.enter_task_home(image, state, boxes, now)
                    return
                self.task_yielded = True
                return
        if self.red_level_goal and self.goal_reached and state in (ScreenState.HOME, ScreenState.GATE_LIST):
            self.goal_finished = True
            return
        if self.manual_in_use and state == ScreenState.DUEL_RUNNING:
            # Attaching to an ordinary duel must use the duel timer too.
            if self.manual_started_at is None:
                self.manual_started_at = now
            if now - self.manual_started_at > float(self.config["timers"].get("duel_timeout_seconds", 600)):
                self.pause_with_diagnostic("manual_duel_timeout")
                return
            if not self.run_duel_policy(text, image, boxes):
                self.pause_with_diagnostic("manual_policy_unavailable")
            return
        if state != ScreenState.HOME and now - self.state_since > float(self.config["timers"]["action_timeout_seconds"]):
            self.pause_with_diagnostic("state_timeout")
            return
        if state == ScreenState.REWARD_MULTIPLIER:
            self.select_reward_multiplier(image,boxes)
            return
        if state == ScreenState.HOME:
            if self.blue_training and self.training_gate_waiting() and not self.should_cleanup_wanderers():
                self.log_training_wait()
                return
            if self.red_level_goal and self.goal_character is None:
                if not self.click_configured("character_open"):
                    self.pause_with_diagnostic("goal_character_open_unconfigured")
                return
            if self.config.get("features", {}).get("character_switching") and self.confirmed_character is None:
                if not self.click_configured("character_open"):
                    self.pause_with_diagnostic("character_open_unconfigured")
                return
            if self.character_target_reached(image):
                if self.click_configured("character_open"):
                    return
                self.pause_with_diagnostic("character_open_unconfigured")
                return
            if self.cleanup_wanderers(image):
                return
            if self.cleanup_once and self.cleanup_finished:
                return
            fixed_home = self.config.get("cleanup", {}).get("fixed_home")
            if self.config.get("features", {}).get("gate_farming") and fixed_home and ("WORLD" in compact.upper() or self.visual_match(image, fixed_home["home_marker"])):
                if not self.click_configured("home_gate_open"):
                    self.pause_with_diagnostic("home_gate_open_unconfigured")
                return
            if self.navigation_enabled and self.config.get("features", {}).get("gate_farming"):
                self.pause_with_diagnostic("new_home_gate_unconfigured")
                return
            if self.blue_training:
                if self.training_gate_waiting():
                    self.log_training_wait()
                    return
                fixed_home = self.config.get("cleanup", {}).get("fixed_home")
                if fixed_home and ("WORLD" in compact.upper() or self.visual_match(image, fixed_home["home_marker"])):
                    if not self.click_configured("home_gate_open"):
                        self.pause_with_diagnostic("home_gate_open_unconfigured")
                    return
                if not self.visual_match(image, self.config["gate_home_marker"]):
                    if not self.click_configured("home_gate_scene"):
                        self.pause_with_diagnostic("gate_home_scene_unconfigured")
                    return
            if not self.config.get("features", {}).get("gate_farming", False):
                if self.config.get("features", {}).get("wanderer_cleanup"):
                    if now >= self.cleanup_idle_until:
                        self.cleanup_idle_until = now + float(self.config.get("cleanup", {}).get("idle_poll_seconds", 5))
                        LOGGER.info("等待下一次路人清理")
                    self.state_since = now
                    return
                self.pause_with_diagnostic("gate_farming_disabled")
                return
            if not self.click_configured("home_portal"):
                self.pause_with_diagnostic("home_portal_unconfigured")
            return
        if state == ScreenState.CHARACTER_PAGE:
            if self.red_level_goal:
                observed = self.observe_goal_character(image, state)
                if observed is None:
                    return
                if not observed:
                    self.pause_with_diagnostic("goal_character_identity_or_level_unreadable")
                    return
                if self.goal_reached:
                    self.goal_finished = True
                    return
                if self.close_skill_panel(image, boxes):
                    return
                if not self.click_configured("portal_back"):
                    self.pause_with_diagnostic("goal_character_back_unconfigured")
                return
            if not self.config.get("features", {}).get("character_switching"):
                if self.config.get("features", {}).get("wanderer_cleanup"):
                    if not self.click_configured("portal_back"):
                        self.pause_with_diagnostic("character_back_unconfigured")
                    return
                self.pause_with_diagnostic("character_switching_disabled")
                return
            observed = self.observe_character(image, state)
            if observed is None:
                return
            if not observed:
                self.pause_with_diagnostic("character_identity_or_level_unreadable")
                return
            if self.config.get("task_training") and self.character_target_reached(image) and not self.blue_training.get("switch_characters", True):
                self.training_finished = True
                return
            name = "character_switch" if self.character_target_reached(image) else "portal_back"
            if name == "portal_back" and self.close_skill_panel(image, boxes):
                return
            if not self.click_configured(name):
                self.pause_with_diagnostic("character_navigation_unconfigured")
            return
        if state == ScreenState.CHARACTER_SELECT:
            if self.pending_character:
                if "确认" not in compact:
                    if now - self.last_action_at < 8:
                        return
                    self.pause_with_diagnostic("character_confirmation_missing")
                    return
                if not self.click_configured("character_confirm"):
                    self.pause_with_diagnostic("character_confirm_unconfigured")
                return
            if self.blue_training and self.confirmed_character is None and self.pending_character is None:
                if not self.click_configured("character_close"):
                    self.pause_with_diagnostic("training_character_close_unconfigured")
                return
            if self.red_level_goal:
                if not self.click_configured("character_close"):
                    self.pause_with_diagnostic("goal_character_close_unconfigured")
                return
            if not self.config.get("features", {}).get("character_switching", False):
                if self.config.get("features", {}).get("wanderer_cleanup"):
                    if not self.click_configured("character_close"):
                        self.pause_with_diagnostic("character_close_unconfigured")
                    return
                self.pause_with_diagnostic("character_switching_disabled")
                return
            if not self.select_next_character(image):
                self.pause_with_diagnostic("no_next_character_configured")
            return
        if state == ScreenState.GATE_SWITCH:
            if self.blue_training and (self.confirmed_character is None or self.character_target_reached(image) or self.should_cleanup_wanderers() or self.training_gate_waiting()):
                if not self.click_configured("portal_back"):
                    self.pause_with_diagnostic("training_selector_back_unconfigured")
                return
            if self.red_level_goal and self.goal_character is None:
                self.pause_with_diagnostic("goal_character_not_confirmed")
                return
            if not self.config.get("features", {}).get("gate_farming"):
                self.pause_with_diagnostic("gate_farming_disabled")
                return
            kind = self.requested_gate or self.config.get("gates", {}).get("priority", "blue")
            if self.config.get("gate_menu"):
                target = self.config["gates"]["blue"].get("target") if kind == "blue" else None
                if target:
                    self.blue_target_world_selected = self.blue_target_duel_opened = False
                    self.select_blue_gate_world(image, self.config["gate_menu"], target)
                else:
                    self.select_gate_by_anchor(image, kind)
                return
            gate = self.config.get("gates", {}).get(kind, {})
            if gate.get("enabled") and gate.get("position"):
                self.perform_click(gate["position"], f"选择{kind}传送门")
            else:
                self.pause_with_diagnostic("gate_selector_unconfigured")
            return
        if state == ScreenState.GATE_LIST:
            if self.blue_training and (self.confirmed_character is None or self.training_gate_waiting()):
                if not self.click_configured("portal_back"):
                    self.pause_with_diagnostic("training_gate_back_unconfigured")
                return
            if self.red_level_goal and self.goal_character is None:
                if not self.click_configured("portal_back"):
                    self.pause_with_diagnostic("goal_portal_back_unconfigured")
                return
            if self.should_cleanup_wanderers():
                if not self.click_configured("portal_back"):
                    self.pause_with_diagnostic("portal_back_unconfigured")
                return
            if not self.config.get("features", {}).get("gate_farming", False):
                self.pause_with_diagnostic("gate_farming_disabled")
                return
            if self.character_target_reached(image) or self.should_cleanup_wanderers():
                if not self.click_configured("portal_back"):
                    self.pause_with_diagnostic("portal_back_unconfigured")
                return
            if not self.choose_gate(image, text):
                self.pause_with_diagnostic("no_gate_resource_or_position")
            return
        if state == ScreenState.GATE_DETAIL:
            if self.config.get("task_training") and now - self.state_since < 15:
                return
            if self.red_level_goal or self.blue_training:
                self.pause_with_diagnostic("goal_gate_type_unconfirmed")
                return
            if not self.cleanup_active and not self.config.get("features", {}).get("gate_farming"):
                self.pause_with_diagnostic("gate_farming_disabled")
                return
            if not self.click_configured("gate_duel"):
                self.pause_with_diagnostic("gate_duel_unconfigured")
            return
        if state == ScreenState.LEVEL_UP_NOTICE:
            # Dismiss only the calibrated overlay; read identity and level on
            # the underlying settlement before deciding whether to switch.
            if not self.click_configured("level_up_notice_close"):
                self.pause_with_diagnostic("level_up_notice_close_unconfigured")
            return
        if state == ScreenState.REWARD_ANIMATION:
            self.click_configured("reward_animation_skip")
            return
        if state == ScreenState.RESOURCE_NOTICE and self.config.get("task_training"):
            self.block_blue_gate("游戏提示次数或资源不足")
            position = text_target(boxes, ["好", "关闭", "返回"], [0.30, 0.25, 0.71, 0.96], image.size) if boxes else None
            if position:
                self.perform_click(position, "关闭资源不足提示")
            else:
                self.pause_with_diagnostic("resource_notice_button_unreadable")
            return
        if state == ScreenState.DIALOG:
            if not self.home_entry_pending and not self.cleanup_active and not self.config.get("features", {}).get("gate_farming"):
                self.pause_with_diagnostic("gate_farming_disabled")
                return
            if not self.click_configured("dialog_next"):
                self.pause_with_diagnostic("dialog_next_unconfigured")
            return
        if state == ScreenState.DUEL_READY:
            if self.blue_training and not self.cleanup_active:
                if self.confirmed_character is None or self.character_target_reached(image) or self.should_cleanup_wanderers() or self.training_gate_waiting():
                    if not self.click_configured("portal_back"):
                        self.pause_with_diagnostic("training_ready_back_unconfigured")
                    return
                if (self.training_kind == "blue") != ("剩余次数" in text):
                    self.pause_with_diagnostic("training_only_blue_gate_allowed")
                    return
                self.active_gate = self.training_kind
                challenge_level = self.config["gates"][self.training_kind].get("challenge_level")
                if challenge_level and self.ready_gate_challenge_level(image) != challenge_level:
                    LOGGER.warning("决斗准备页无法确认%s门挑战等级 %s", self.training_kind, challenge_level)
                    self.pause_with_diagnostic("gate_ready_challenge_level_mismatch")
                    return
                if self.training_kind == "blue" and self.config["gates"]["blue"].get("target"):
                    if not self.blue_target_world_selected or not self.blue_target_duel_opened:
                        self.pause_with_diagnostic("blue_gate_target_not_verified")
                        return
                    target = self.config["gates"]["blue"]["target"]
                    ready_name = self.blue_gate_opponent(image, target["world"])
                    if ready_name is not None and ready_name != target["character"]:
                        self.pause_with_diagnostic("blue_gate_ready_opponent_mismatch")
                        return
            if self.red_level_goal:
                if self.goal_character is None:
                    if not self.click_configured("portal_back"):
                        self.pause_with_diagnostic("goal_portal_back_unconfigured")
                    return
                if self.goal_reached or self.active_gate != "red" or "剩余次数" in text:
                    self.pause_with_diagnostic("goal_only_red_gate_allowed")
                    return
            if not self.cleanup_active and not self.config.get("features", {}).get("gate_farming"):
                self.pause_with_diagnostic("gate_farming_disabled")
                return
            if not self.cleanup_active:
                kind = self.active_gate
                if kind is None:
                    kind = "blue" if "剩余次数" in text else None
                    red = self.config.get("gates", {}).get("red", {})
                    if kind is None and any(word in text for word in red.get("ready_keywords", [])):
                        kind = "red"
                if kind is None:
                    self.pause_with_diagnostic("duel_source_unknown")
                    return
                if kind == "blue" and self.config.get("deck", {}).get("mode", "native") != "manual":
                    left = parse_daily_remaining(text)
                    if left is None:
                        self.pause_with_diagnostic("blue_daily_count_unreadable")
                        return
                    if left == 0 and self.config.get('deck',{}).get('manual_fallback') and self.config['deck']['manual_profile'].get('verified'):
                        self.manual_in_use=True
                        LOGGER.info('蓝门自动次数耗尽，改用脚本点击出牌')
                    elif left == 0:
                        if self.blue_training:
                            self.block_blue_gate("今日自动决斗次数为零")
                        else:
                            self.blue_exhausted_date = datetime.now().date().isoformat()
                        self.active_gate = None
                        if not self.click_configured("portal_back"):
                            self.pause_with_diagnostic("blue_daily_exhausted")
                        return
            elif not self.pending_wanderer:
                self.pause_with_diagnostic("cleanup_duel_source_unknown")
                return
            special = self.cleanup_active and self.pending_wanderer and self.pending_cleanup_kind != 'standard'
            if self.cleanup_active and self.pending_wanderer:
                excluded = self.config["cleanup"].get("exclude_ready_keywords", [])
                if (any(word in compact for word in ('无名训练师','决斗训练师','前往商店','购买'))
                        or (self.pending_cleanup_kind=='vagabond' and not any(w in compact for w in ('无名决斗者','流浪者')))
                        or (not special and any(word in text for word in excluded))):
                    self.reject_wanderer()
                    if not self.click_configured("portal_back"):
                        self.pause_with_diagnostic("unexpected_cleanup_opponent")
                    return
            mode = 'manual' if self.manual_in_use else self.config.get("deck", {}).get("mode", "native")
            if special and '奖励倍率' not in compact:
                self.reward_bar_missing_samples = 0
                self.reward_selection = None
                self.reward_selection_attempts = 0
            elif self.ensure_reward_multiplier(image,text,boxes,gate_ready=not self.cleanup_active):
                return
            action_name = "manual_duel" if mode == "manual" else "auto_duel"
            if mode == "manual" and not self.config.get("features", {}).get("equip_cards"):
                self.pause_with_diagnostic("manual_play_disabled")
                return
            if not self.click_configured(action_name):
                self.pause_with_diagnostic("auto_duel_unconfigured")
            else:
                self.arm_pve_memory_win(now)
                if mode == "manual":
                    self.manual_started_at = now
                    self.manual_policy.reset()
                    self.click_policy.reset()
                    self.result_counted=False
                else:
                    self.auto_duel_started_at = now
                    self.result_counted = False
            return
        if state == ScreenState.DUEL_RUNNING:
            if self.home_entry_pending and not self.manual_in_use:
                self.auto_duel_started_at = now
                return
            if self.result_counted and self.config.get("deck", {}).get("mode") == "native" and now - self.last_action_at < 30:
                # Windows capture can retain a final battle frame after OK.
                return
            if not self.config.get("features", {}).get("equip_cards", False):
                self.pause_with_diagnostic("duel_play_unconfigured")
                return
            if not self.run_duel_policy(text, image, boxes):
                self.pause_with_diagnostic("manual_duel_required")
            return
        if state == ScreenState.CLEANUP_NOTICE:
            self.reject_wanderer()
            if boxes:
                position = text_target(boxes, ["关闭", "好", "返回"], [0.30, 0.25, 0.71, 0.96], image.size)
                if position:
                    self.perform_click(position, "关闭路人耗尽提示")
                    return
            self.pause_with_diagnostic("cleanup_notice_unverified")
            return
        action = self.verified_action(state)
        if action and boxes and state in (ScreenState.ITEM_REWARD, ScreenState.ACTIVITY_REWARD):
            position = text_target(boxes, ["好"], [0.30, 0.50, 0.71, 0.85], image.size)
            if position:
                action = (position, action[1])
        if action is None:
            self.pause_with_diagnostic(f"unsupported_{state.value}")
            return
        if state == ScreenState.RESULT:
            if not self.result_counted:
                self.result_counted = True
                self.red_reward_override = None
                self.verified_gate_multiplier = None
                if self.owns_current_result():
                    self.duels_completed += 1
                    if self.metrics:
                        kind = self.pending_cleanup_kind if self.pending_wanderer else self.config.get('_pve_task_kind','other')
                        self.metrics.result(kind,compact,self.pending_cost)
                    self.pending_cost = ()
                self.owned_duel_active = False
                self.settlement_level_pending = bool(self.global_training or self.red_level_goal
                    or self.config.get('features', {}).get('character_switching'))
                if self.event_boss and self.duels_completed >= self.event_boss['duel_limit']:
                    self.task_yield_requested = True
                if self.config.get("task_training") and self.training_kind != "cleanup" and self.duels_completed >= self.blue_training.get("duel_limit", 10):
                    self.task_yield_requested = True
            self.auto_duel_started_at = None
            self.manual_started_at = None
            self.manual_policy.reset()
            self.click_policy.reset()
            self.manual_in_use = self.config.get('deck',{}).get('mode') == 'manual'
            if self.pending_wanderer:
                self.wanderer_result_seen = True
        if self.metrics and self.result_counted and state in (ScreenState.LEVEL_REWARD,ScreenState.SCORE):
            self.metrics.read_rewards(image,self.ocr,state.value)
        if state == ScreenState.LEVEL_REWARD and (self.global_training or self.red_level_goal or self.config.get("features", {}).get("character_switching")):
            observed = self.observe_goal_character(image, state) if self.red_level_goal else self.observe_character(image, state)
            if observed is None:
                return
            if not observed:
                if self.config.get('character_scan',{}).get('enabled') and now-self.state_since < 30:
                    # New characters may unlock several rewards; the upgrade
                    # overlay temporarily covers the shared level position.
                    return
                if self.global_training:
                    # Finish rewards, then verify on the character page before
                    # starting another duel when settlement OCR is obscured.
                    self.settlement_level_pending = True
                    self.perform_click(*action)
                    return
                self.pause_with_diagnostic("result_character_unreadable")
                return
        self.perform_click(*action)

    def run(self, max_actions: int | None = None, max_seconds: float | None = None, cleanup_once: bool = False,
            keep_paused: bool = False, status_callback=None) -> bool:
        if self.dry_run:
            return self._run(max_actions, max_seconds, cleanup_once, keep_paused, status_callback)
        with live_session_lock(ROOT / ".live-session.lock"):
            from idle_pve import IdlePve
            memory_worker = IdlePve()
            self.config['_continuous_memory'] = True
            memory_worker.start(self.config, self.config.get('pve_memory_win',False), self.config.get('pve_score_10000',False),
                                LOGGER.info, acquire_lock=False,
                                blocked=lambda:self.hotkeys.paused or self.hotkeys.quit_requested)
            try:
                return self._run(max_actions, max_seconds, cleanup_once, keep_paused, status_callback)
            finally:
                memory_worker.stop()

    def _run(self, max_actions=None, max_seconds=None, cleanup_once=False, keep_paused=False, status_callback=None):
        self.cleanup_once = cleanup_once
        self.navigation_enabled = self.config.get("navigation", {}).get("enabled", True)
        self.begin_task_level_check()
        if self.navigation_enabled:
            self.request_home_entry("开始任务")
        if cleanup_once and self.red_level_goal:
            raise ValueError("Red level goal and single cleanup cannot run together")
        if cleanup_once and self.config.get("blue_training"):
            raise ValueError("Blue training and single cleanup cannot run together")
        if cleanup_once and not self.config.get("features", {}).get("wanderer_cleanup"):
            raise ValueError("Single cleanup requires wanderer_cleanup to be enabled")
        self.hotkeys.start()
        started_at = time.monotonic()
        resumed = self.hotkeys.resume_generation
        LOGGER.info(
            "助手启动，Tab 暂停/恢复，F9 退出，dry_run=%s。未校准功能不会自动执行。",
            self.dry_run,
        )
        while not self.hotkeys.quit_requested:
            if status_callback is not None:
                status_callback(self)
            finished = self.global_training_complete or self.task_yielded or self.training_finished or self.goal_finished or (cleanup_once and self.cleanup_finished)
            if finished and self.navigation_enabled and not self.home_entry_pending and self.last_state != ScreenState.HOME:
                self.request_home_entry("任务结束")
            if self.task_yielded and not self.home_entry_pending:
                break
            if self.global_training_complete and not self.home_entry_pending and self.last_state == ScreenState.HOME:
                break
            if self.blue_training and self.training_finished and not self.home_entry_pending:
                LOGGER.info("配置角色训练已完成，退出")
                break
            if (self.blue_training or self.event_boss) and self.hotkeys.paused and not keep_paused:
                LOGGER.error("组合训练遇到异常或未校准步骤，退出；未标记为完成")
                break
            if self.red_level_goal and self.goal_finished and not self.home_entry_pending:
                LOGGER.info("红门目标已完成：%s 达到 %s 级；结算已结束，退出", self.goal_character, self.red_level_goal["target_level"])
                break
            if self.red_level_goal and self.hotkeys.paused and not keep_paused:
                LOGGER.error("红门等级任务遇到异常，退出；未达到目标")
                break
            if cleanup_once and self.cleanup_finished and not self.home_entry_pending:
                LOGGER.info("本轮路人清理已结束，退出")
                break
            if cleanup_once and self.hotkeys.paused and not keep_paused:
                LOGGER.error("本轮清理遇到异常，退出；未标记为完成")
                break
            if max_actions is not None and self.action_count >= max_actions:
                LOGGER.info("Action limit reached")
                break
            if max_seconds is not None and time.monotonic() - started_at >= max_seconds:
                LOGGER.info("Time limit reached")
                break
            if self.hotkeys.paused:
                time.sleep(0.2)
                continue
            if self.hotkeys.resume_generation != resumed:
                self.begin_task_level_check()
                self.pause_reason = ""
                self.network_retry_count = 0
                self.network_retry_at = 0
                self.network_disconnected_at = None
                self.title_reentry_started_at = None
                self.recovery_attempts = 0
                resumed = self.hotkeys.resume_generation
                self.state_since = time.monotonic()
                self.same_state_count = 0
                self.last_action_signature = None
                self.repeated_actions = 0
                self.level_candidate = None
                self.level_candidate_samples = 0
                self.roster_candidate = None
                self.roster_candidate_samples = 0
                if self.auto_duel_started_at is not None:
                    self.auto_duel_started_at = time.monotonic()
                if self.navigation_enabled:
                    self.request_home_entry("暂停后恢复任务", interrupted=True)
            try:
                self.process_once()
            except Exception:
                LOGGER.exception("执行失败，已保存诊断截图并暂停")
                self.pause_with_diagnostic("error")
            delay = self.config["timers"]["poll_seconds"]
            if self.blue_training and self.last_state == ScreenState.HOME and self.training_gate_waiting() and not self.should_cleanup_wanderers():
                delay = min(5.0, max(delay, gate_wait_until(self.progress.data, time.time()) - time.time()))
            time.sleep(delay)
        if not self.config.get("task_training") and not self.event_boss:
            self.hotkeys.quit_requested = True
        if self.navigation_enabled and self.home_entry_pending:
            return False
        if self.global_training_complete:
            return True
        if self.red_level_goal:
            return self.goal_finished
        if self.event_boss:
            return self.task_yielded
        if self.blue_training:
            return self.training_finished or self.task_yielded or (cleanup_once and self.cleanup_finished)
        return not cleanup_once or self.cleanup_finished
