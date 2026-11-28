"""Move the game to an enabled virtual monitor, preserving client pixels and restore identity."""
import argparse
import json
from pathlib import Path
import sys
import ctypes
import time
from ctypes import wintypes

import win32api
import win32con
import win32gui
import win32process
from window_layout import enable_dpi_awareness

STATE = Path(__file__).with_name('virtual_display_state.json')


def monitors():
    result = []
    for handle, _, _ in win32api.EnumDisplayMonitors():
        info = win32api.GetMonitorInfo(handle)
        device = info['Device']
        adapter = ''
        for i in range(32):
            try:
                entry = win32api.EnumDisplayDevices(None, i)
            except Exception:
                break
            if entry.DeviceName == device:
                adapter = entry.DeviceString
                break
        result.append({'device': device, 'adapter': adapter, 'rect': info['Monitor'],
                       'work': info['Work'], 'primary': bool(info['Flags'] & 1)})
    return result


def game_window():
    candidates = []
    def visit(hwnd, _):
        if win32gui.IsWindowVisible(hwnd) and 'yu-gi-oh! duel links' in win32gui.GetWindowText(hwnd).lower():
            pid = win32process.GetWindowThreadProcessId(hwnd)[1]
            process = win32api.OpenProcess(0x1000, False, pid)
            try:
                query = ctypes.WinDLL('kernel32', use_last_error=True).QueryFullProcessImageNameW
                query.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
                capacity = wintypes.DWORD(32768)
                path = ctypes.create_unicode_buffer(capacity.value)
                if not query(int(process), 0, path, ctypes.byref(capacity)):
                    raise ctypes.WinError(ctypes.get_last_error())
                exe = path.value
            finally:
                process.Close()
            if Path(exe).name.lower() == 'dlpc.exe':
                candidates.append((hwnd, pid, exe))
    win32gui.EnumWindows(visit, None)
    if len(candidates) != 1:
        raise RuntimeError('需要唯一的游戏窗口')
    return candidates[0]


def hide():
    displays = monitors()
    targets = [m for m in displays if not m['primary'] and
               any(word in m['adapter'].lower() for word in ('virtual display', 'iddsample', 'mttvdd'))]
    if len(targets) != 1:
        raise RuntimeError('未找到唯一、已启用且非主屏的虚拟显示器；没有移动游戏')
    hwnd, pid, exe = game_window()
    if win32gui.IsIconic(hwnd):
        raise RuntimeError('测试前请先展开游戏')
    if STATE.exists():
        raise RuntimeError('已有窗口恢复记录，请先执行 restore')
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    x, y, r, b = targets[0]['work']
    width, height = right-left, bottom-top
    if width > r-x or height > b-y:
        raise RuntimeError('虚拟屏幕不足以容纳当前游戏窗口；没有移动游戏')
    client = win32gui.GetClientRect(hwnd)
    state = {'hwnd': hwnd, 'pid': pid, 'exe': exe, 'rect': [left, top, right, bottom],
             'client_size': [client[2], client[3]], 'target': targets[0]}
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
    win32gui.SetWindowPos(hwnd, 0, x+(r-x-width)//2, y+(b-y-height)//2, width, height,
                          win32con.SWP_NOACTIVATE | win32con.SWP_NOZORDER)
    # WM_DPICHANGED can halve/double the window after crossing monitors.
    time.sleep(.4)
    actual = win32gui.GetWindowRect(hwnd)
    client_after = win32gui.GetClientRect(hwnd)
    width = client[2] + actual[2]-actual[0]-client_after[2]
    height = client[3] + actual[3]-actual[1]-client_after[3]
    if width > r-x or height > b-y:
        restore()
        raise RuntimeError('跨屏缩放后窗口超出虚拟屏幕，已恢复')
    win32gui.SetWindowPos(hwnd, 0, x+(r-x-width)//2, y+(b-y-height)//2, width, height,
                          win32con.SWP_NOACTIVATE | win32con.SWP_NOZORDER)
    print(json.dumps(state, ensure_ascii=False))


def restore():
    state = json.loads(STATE.read_text(encoding='utf-8'))
    hwnd, pid, exe = game_window()
    if (hwnd, pid, exe) != (state['hwnd'], state['pid'], state['exe']):
        raise RuntimeError('游戏窗口已改变，拒绝向旧句柄恢复')
    left, top, right, bottom = state['rect']
    primary = next(m for m in monitors() if m['primary'])['work']
    width, height = right-left, bottom-top
    left = max(primary[0], min(left, primary[2]-width))
    top = max(primary[1], min(top, primary[3]-height))
    win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
    win32gui.SetWindowPos(hwnd, 0, left, top, width, height, win32con.SWP_NOACTIVATE | win32con.SWP_NOZORDER)
    time.sleep(.4)
    win32gui.SetWindowPos(hwnd, 0, left, top, width, height, win32con.SWP_NOACTIVATE | win32con.SWP_NOZORDER)
    STATE.replace(STATE.with_name('virtual_display_state_restored.json'))
    print('游戏已恢复至主屏')


if __name__ == '__main__':
    enable_dpi_awareness()
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['status', 'hide', 'restore'])
    args = parser.parse_args()
    if args.action == 'status':
        print(json.dumps(monitors(), ensure_ascii=False, indent=2))
    elif args.action == 'hide':
        from duel_assist import ROOT, live_session_lock
        with live_session_lock(ROOT/'.live-session.lock'):
            hide()
    else:
        from duel_assist import ROOT, live_session_lock
        with live_session_lock(ROOT/'.live-session.lock'):
            restore()
