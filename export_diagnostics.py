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
        for name in ('gui.log', 'display_profile.json'):
            path = folder/name
            if path.is_file():
                with path.open('rb') as stream:
                    stream.seek(max(0, path.stat().st_size-2*1024*1024))
                    data = stream.read().decode('utf-8', errors='replace')
                archive.writestr(name, redact(data))
        if screenshots:
            images = sorted(folder.glob('*.png'), key=lambda p:p.stat().st_mtime, reverse=True)[:2]
            for path in images:
                if path.stat().st_size <= 8*1024*1024:
                    archive.write(path, 'screenshots/'+path.name)
        archive.writestr('说明.txt', '仅本地生成，未上传。未包含配置、凭据或签名密钥。日志做了基础脱敏，分享前请检查；截图可能包含游戏昵称。')
    return destination


def main():
    print(export(Path(__file__).resolve().parent))


if __name__ == '__main__': main()
