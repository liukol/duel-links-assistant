"""Physical monitor metrics and portable client-area layout for the game."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import math

import win32con
import win32gui
import win32process
import time

DEFAULT_LAYOUT = {
    'canonical_size': [1626, 971],
    'reference_content_rect': [13, 58, 1613, 958],
}


def enable_dpi_awareness():
    """Check return values: an exported API can still reject the request."""
    user32 = ctypes.windll.user32
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return 'per_monitor_v2'
    except (AttributeError, OSError):
        pass
    try:
        if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:
            return 'per_monitor'
    except (AttributeError, OSError):
        pass
    # A host may have set the process context already; give this worker its
    # own physical-pixel context instead of silently accepting virtualization.
    try:
        user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        if user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4)):
            return 'thread_per_monitor_v2'
    except (AttributeError, OSError):
        pass
    if user32.SetProcessDPIAware():
        return 'system'
    return 'existing_context'


def validate_layout(layout):
    size = layout.get('canonical_size')
    rect = layout.get('reference_content_rect')
    if not isinstance(size, (list, tuple)) or len(size) != 2 or any(type(v) is not int or v <= 0 for v in size):
        raise ValueError('client_layout.canonical_size 必须是两个正整数')
    if not isinstance(rect, (list, tuple)) or len(rect) != 4 or any(type(v) is not int for v in rect):
        raise ValueError('client_layout.reference_content_rect 必须是四个整数')
    l, t, r, b = rect
    if not (0 <= l < r <= size[0] and 0 <= t < b <= size[1]):
        raise ValueError('参考游戏内容区超出参考截图范围')


def map_point(relative, client_rect, layout):
    validate_layout(layout)
    x, y = relative
    cw, ch = layout['canonical_size']
    rl, rt, rr, rb = layout['reference_content_rect']
    x, y = (x*cw-rl)/(rr-rl), (y*ch-rt)/(rb-rt)
    if not (-1e-9 <= x <= 1+1e-9 and -1e-9 <= y <= 1+1e-9):
        raise ValueError('点击落在参考标题栏或游戏内容区之外')
    left, top, right, bottom = client_rect
    # Pixels at right/bottom are outside the client RECT.
    return (left + min(right-left-1, round((right-left)*max(0, min(1, x)))),
            top + min(bottom-top-1, round((bottom-top)*max(0, min(1, y)))))


WINDOW_RESOLUTIONS = ((960,540), (1280,720), (1600,900), (1920,1080), (2560,1440), (3840,2160))


def validate_client_size(size):
    if (not isinstance(size, (list, tuple)) or len(size) != 2
            or any(type(value) is not int for value in size)
            or size[0] < 704 or size[0] * 9 != size[1] * 16):
        raise ValueError('游戏窗口尺寸必须为 16:9，最小 704×396')


def fullscreen_rect(monitor):
    left, top, right, bottom = monitor
    width, height = fit_client_size((right-left, bottom-top), (0, 0), (right-left, bottom-top))
    x, y = left+(right-left-width)//2, top+(bottom-top-height)//2
    return x, y, x+width, y+height


def fit_client_size(work_size, border_size, preferred=(1600, 900)):
    available = (work_size[0]-border_size[0], work_size[1]-border_size[1])
    factor = min(1, available[0]/preferred[0], available[1]/preferred[1])
    # Keep exactly 16:9 even on a smaller monitor; never crop the bottom buttons.
    unit = math.floor(min(preferred[0]/16, preferred[1]/9)*factor)
    if unit < 1:
        raise RuntimeError('显示器工作区不足以显示游戏窗口')
    return 16*unit, 9*unit


class MonitorInfo(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', wintypes.RECT),
                ('rcWork', wintypes.RECT), ('dwFlags', wintypes.DWORD)]


def display_profile(hwnd):
    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
    monitor = user32.MonitorFromWindow(hwnd, 2)
    info = MonitorInfo()
    info.cbSize = ctypes.sizeof(info)
    if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        raise RuntimeError('无法读取游戏所在显示器')
    dpi_x, dpi_y = wintypes.UINT(), wintypes.UINT()
    try:
        api = ctypes.windll.shcore.GetDpiForMonitor
        api.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT)]
        if api(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) != 0:
            raise OSError('GetDpiForMonitor failed')
        source = 'monitor'
    except (AttributeError, OSError):
        # Window DPI is diagnostic only; game processes can be DPI unaware.
        dpi_x.value = dpi_y.value = user32.GetDpiForWindow(hwnd)
        source = 'window_fallback'
    rect = lambda r: [r.left, r.top, r.right, r.bottom]
    return {'monitor_rect': rect(info.rcMonitor), 'work_rect': rect(info.rcWork),
            'resolution': [info.rcMonitor.right-info.rcMonitor.left, info.rcMonitor.bottom-info.rcMonitor.top],
            'dpi': [dpi_x.value, dpi_y.value], 'scale_percent': round(dpi_x.value/96*100),
            'scale_source': source,
            'virtual_desktop_rect': [user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),
                                     user32.GetSystemMetrics(76)+user32.GetSystemMetrics(78),
                                     user32.GetSystemMetrics(77)+user32.GetSystemMetrics(79)]}


def prepare_game_window(game, settings, resize=False):
    """Fit the physical client, then verify what the game actually accepted."""
    enable_dpi_awareness()  # GUI workers have their own thread DPI context.
    user32 = ctypes.windll.user32
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wintypes.UINT]
    if user32.IsIconic(game.hwnd):
        raise RuntimeError('游戏窗口已最小化，请先恢复窗口')
    if resize and user32.IsZoomed(game.hwnd):
        user32.ShowWindow(game.hwnd, 9)  # restore, before measuring decoration
        time.sleep(.15)
    for attempt in range(3):
        profile = display_profile(game.hwnd)
        outer = game.outer_rect
        client = game.rect
        actual = (client[2]-client[0], client[3]-client[1])
        borders = (outer[2]-outer[0]-actual[0], outer[3]-outer[1]-actual[1])
        wl, wt, wr, wb = profile['work_rect']
        preferred = tuple(settings.get('target_client_size', [1600, 900]))
        style = win32gui.GetWindowLong(game.hwnd, win32con.GWL_STYLE)
        borderless = not style & win32con.WS_CAPTION and tuple(client) == fullscreen_rect(profile['monitor_rect'])
        if borderless:
            profile.update(client_rect=list(client), outer_rect=list(outer), client_size_physical=list(actual),
                           target_client_size=list(actual), preferred_client_size=list(preferred),
                           small_screen_fallback=False, borderless=True)
            return profile
        target = fit_client_size((wr-wl, wb-wt), borders, preferred)
        if not settings.get('fit_small_screen', True) and target != preferred:
            raise RuntimeError(f'显示器工作区放不下{preferred[0]}×{preferred[1]}，请允许小屏幕适配')
        in_work = wl <= outer[0] and wt <= outer[1] and outer[2] <= wr and outer[3] <= wb
        profile.update(client_rect=list(client), outer_rect=list(outer), client_size_physical=list(actual),
                       target_client_size=list(target), preferred_client_size=list(preferred),
                       small_screen_fallback=target != preferred)
        if not resize or (actual == target and in_work):
            return profile
        if attempt == 2:
            raise RuntimeError(f'游戏窗口未接受目标尺寸{target}，实际为{actual}；请切换窗口模式')
        if not style & win32con.WS_CAPTION:
            raise RuntimeError('请先将游戏切换为窗口模式，再启动脚本适配')
        width, height = target[0]+borders[0], target[1]+borders[1]
        x = max(wl, min(outer[0], wr-width))
        y = max(wt, min(outer[1], wb-height))
        if not user32.SetWindowPos(game.hwnd, 0, x, y, width, height, 0x0014):  # NOZORDER | NOACTIVATE
            raise RuntimeError('无法调整游戏窗口尺寸')
        time.sleep(.2)



def change_game_display(game, settings, fullscreen, state_path):
    """Apply reversible borderless fullscreen or resize the game client."""
    enable_dpi_awareness()
    hwnd = game.hwnd
    if win32gui.IsIconic(hwnd):
        raise RuntimeError('请先展开游戏窗口')
    identity = [hwnd, win32process.GetWindowThreadProcessId(hwnd)[1]]
    saved = None
    if state_path.exists():
        record = json.loads(state_path.read_text(encoding='utf-8'))
        if record.get('window') == identity:
            saved = record

    if ctypes.windll.user32.IsZoomed(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        time.sleep(.15)
    style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
    previous = game.outer_rect
    flags = win32con.SWP_NOACTIVATE | win32con.SWP_NOZORDER | win32con.SWP_FRAMECHANGED

    def apply_style_and_rect(window_style, rect):
        left, top, right, bottom = rect
        win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, ctypes.c_int32(window_style).value)
        win32gui.SetWindowPos(hwnd, 0, left, top, right-left, bottom-top, flags)
        time.sleep(.3)

    if fullscreen:
        target = fullscreen_rect(display_profile(hwnd)['monitor_rect'])
        if not style & win32con.WS_CAPTION:
            if tuple(game.rect) == target:
                return game.size
            raise RuntimeError('请先将游戏切换到窗口模式，再开启无边框全屏')
        record = {'window':identity, 'style':style, 'rect':list(previous)}
        temporary = state_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(record),encoding='utf-8')
        temporary.replace(state_path)
        try:
            borderless = (style & ~win32con.WS_OVERLAPPEDWINDOW) | win32con.WS_POPUP
            apply_style_and_rect(borderless,target)
            if tuple(game.rect) != target:
                raise RuntimeError('游戏未接受无边框全屏尺寸')
        except Exception:
            apply_style_and_rect(style,previous)
            state_path.unlink(missing_ok=True)
            raise
        return game.size

    if not style & win32con.WS_CAPTION and not saved:
        raise RuntimeError('没有助手保存的窗口状态，请先在游戏中切回窗口模式')
    try:
        if saved and not style & win32con.WS_CAPTION:
            apply_style_and_rect(saved['style'],saved['rect'])
        profile = prepare_game_window(game, settings, resize=True)
        if not win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE) & win32con.WS_CAPTION:
            raise RuntimeError('游戏未恢复窗口模式')
    except Exception:
        apply_style_and_rect(style,previous)
        raise
    if saved:
        state_path.unlink(missing_ok=True)
    return tuple(profile['client_size_physical'])
