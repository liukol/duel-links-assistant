"""Read-only Windows checks, executed outside Tk."""
import ctypes as c
from ctypes import wintypes as w
import hashlib
from functools import lru_cache
from pathlib import Path
import tempfile

@lru_cache(maxsize=12)
def file_hash(path, size, modified):
    result = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''): result.update(block)
    return result.hexdigest()

def digest(path):
    stat = path.stat()
    return file_hash(str(path), stat.st_size, stat.st_mtime_ns)

def process_info(hwnd):
    import win32api, win32con, win32process, win32security
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    handle = win32api.OpenProcess(0x1000, False, pid)
    token = None
    try:
        token = win32security.OpenProcessToken(handle, win32con.TOKEN_QUERY)
        elevated = bool(win32security.GetTokenInformation(token, win32security.TokenElevation))
        api = c.WinDLL('kernel32', use_last_error=True)
        api.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)]
        api.QueryFullProcessImageNameW.restype = w.BOOL
        length = w.DWORD(32768); buffer = c.create_unicode_buffer(length.value)
        if not api.QueryFullProcessImageNameW(int(handle), 0, buffer, c.byref(length)):
            raise OSError('无法查询游戏路径')
        return Path(buffer.value), elevated
    finally:
        if token is not None: token.Close()
        handle.Close()

def check(root, config, plan):
    import win32gui
    from duel_assist import find_game_window
    rows = []
    def add(ok, label, hint='', warning=False):
        rows.append({'ok':bool(ok), 'warning':warning, 'label':label, 'hint':hint})
    try:
        with tempfile.TemporaryFile(dir=root): pass
        add(True, '配置与更新目录可写')
    except OSError:
        add(False, '安装目录不可写', '重新安装到默认用户目录')
    try:
        hwnd = find_game_window(config['window']['title_contains'])
        if hwnd is None:
            add(False, '未找到唯一游戏窗口', '打开游戏并关闭重复窗口后重新检测')
            return rows
        add(True, '已找到游戏窗口')
        add(not win32gui.IsIconic(hwnd), '游戏窗口状态', '还原游戏窗口；后台模式允许遮挡，不支持最小化')
        exe, elevated = process_info(hwnd)
        add(elevated == bool(c.windll.shell32.IsUserAnAdmin()), '游戏与助手权限一致', '关闭游戏和助手，以相同权限重新启动')
        orb=any(t['kind']=='orb' for t in plan.get('tasks',[]))
        if orb:
            add(True,'角色对战仅用前台操作，整个队列禁用加速和战斗辅助')
        if plan.get('background_input') and any(t['kind']!='orb' for t in plan.get('tasks',[])):
            from background_input import SUPPORTED_SHA256
            path = exe.parent/'UnityPlayer.dll'
            add(path.is_file() and digest(path) == SUPPORTED_SHA256, '后台输入版本兼容', '当前版本未验证，请关闭后台操作后重试')
        if not orb and (plan.get('pve_memory_win') or plan.get('custom_assessment', {}).get('enabled')):
            from pve_memory import ENGINE_BUILDS
            paths = list(exe.parent.glob('**/duel.dll'))
            add(bool(paths) and all(digest(p) in ENGINE_BUILDS for p in paths), '战斗辅助版本兼容', '关闭快速胜利和自定义结算，或等待适配版本')
        add(True, '画面识别及输入效果需运行时确认', warning=True)
    except Exception as exc:
        add(False, '自检未完成', str(exc))
    return rows

def passed(rows):
    return bool(rows) and all(row['ok'] or row.get('warning') for row in rows)
