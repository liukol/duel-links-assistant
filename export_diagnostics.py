"""Bounded local diagnostics with basic redaction; never uploads data."""
import json
import platform
import re
import zipfile
from datetime import datetime
from pathlib import Path


def redact(text):
    home = str(Path.home())
    for value in (home, home.replace('\\', '/')):
        text = re.sub(re.escape(value), '<USER>', text, flags=re.I)
    text = re.sub(r'(?i)(https?://)[^\s/]+', r'\1<HOST>', text)
    text = re.sub(r'(?i)((?:password|passwd|token|secret|密码)\s*[=:：]\s*)[^\s,;]+', r'\1<REDACTED>', text)
    return text


SESSION_START = 'DL_DIAGNOSTIC_SESSION_START'
SCREENSHOT = re.compile(r'诊断截图:[^\r\n]*?(\d{8}_\d{6}_\d{6}_[a-zA-Z0-9_-]+\.png)[ \t]*\r?$', re.M)


def bounded_tail(path, limit):
    if path.is_symlink():
        return ''
    try:
        with path.open('rb') as stream:
            size = stream.seek(0, 2)
            stream.seek(max(0, size-limit))
            data = stream.read(limit)
    except OSError:
        return ''
    if size > limit:
        # Do not export a partial first line, which may lack its redaction key.
        data = data.partition(b'\n')[2]
    return data.decode('utf-8', errors='replace')


def recent_session_logs(folder):
    logs = []
    for name in ('gui.log', 'gui.log.1', 'gui.log.2', 'gui.log.3'):
        data = bounded_tail(folder/name, 4*1024*1024)
        marker = data.rfind(SESSION_START)
        if marker >= 0:
            data = data[data.rfind('\n', 0, marker)+1:]
        if data:
            logs.append((name, data))
        if marker >= 0:
            break
    return logs


def export(root, screenshots=False):
    root = Path(root)
    folder = root/'diagnostics'; folder.mkdir(exist_ok=True)
    destination = folder/f'诊断包_{datetime.now():%Y%m%d_%H%M%S_%f}.zip'
    from release_notice import VERSION
    info = {'version': VERSION, 'platform': platform.platform(), 'python':platform.python_version()}
    try:
        import win32api
        info['monitors'] = [win32api.GetMonitorInfo(m[0]) for m in win32api.EnumDisplayMonitors()]
    except Exception as exc:
        info['monitors_error'] = str(exc)
    with zipfile.ZipFile(destination, 'x', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('environment.json', redact(json.dumps(info, ensure_ascii=False, indent=2, default=str)))
        logs = recent_session_logs(folder)
        for name, data in logs:
            archive.writestr(name, redact(data))
        data = bounded_tail(folder/'display_profile.json', 2*1024*1024)
        if data:
            archive.writestr('display_profile.json', redact(data))
        if screenshots:
            names = []
            for _, data in logs:
                for name in reversed(SCREENSHOT.findall(data)):
                    if name not in names:
                        names.append(name)
            added = 0
            for name in names:
                path = folder / name
                if path.is_file() and not path.is_symlink():
                    try:
                        with path.open('rb') as stream:
                            data = stream.read(8*1024*1024 + 1)
                    except OSError:
                        continue
                    if len(data) <= 8*1024*1024:
                        archive.writestr('screenshots/'+name, data)
                        added += 1
                        if added == 2:
                            break
        archive.writestr('说明.txt', '仅本地生成，未上传。未包含配置、凭据或签名密钥。日志按最近任务截取，旧版无会话标记时仅取有限轮转日志。截图仅包含日志关联项，可能含游戏昵称。分享前请检查。')
    return destination


def main():
    print(export(Path(__file__).resolve().parent))


if __name__ == '__main__': main()
