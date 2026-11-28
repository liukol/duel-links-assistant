"""Detached installer: wait for GUI exit, backup, replace, health check, rollback."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid
from online_update import allowed_path


def wait_process(pid):
    if os.name != 'nt':
        raise RuntimeError('独立更新器只支持 Windows')
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.OpenProcess.restype = ctypes.c_void_p
    api.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    api.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = api.OpenProcess(0x100000, False, pid)
    if not handle:
        if ctypes.get_last_error() == 87: return
        raise OSError('无法确认助手是否退出')
    try:
        if api.WaitForSingleObject(handle, 120000) != 0:
            raise RuntimeError('等待助手退出超时，未开始安装')
    finally:
        api.CloseHandle(handle)


def replace_files(root, stage, backup):
    paths = sorted(p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file())
    if not paths or any(not allowed_path(p) for p in paths): raise ValueError('更新暂存文件不合法')
    changed = []
    try:
        for name in paths:
            target = root/name
            if not target.resolve().is_relative_to(root.resolve()): raise ValueError('目标路径越界')
            existed = target.exists()
            if existed:
                saved = backup/name; saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, saved)
            changed.append((name, existed))
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name+'.update-tmp')
            shutil.copy2(stage/name, temporary); temporary.replace(target)
    except Exception:
        rollback(root, backup, changed)
        raise
    return changed


def rollback(root, backup, changed):
    for name, existed in reversed(changed):
        target = root/name
        if existed: shutil.copy2(backup/name, target)
        elif target.is_file(): target.unlink()


def run(root, workspace, pid, python=None, health_timeout=45):
    result = root/'update_result.json'
    backup = workspace/'backup'; backup.mkdir(exist_ok=True)
    python = Path(python) if python else root/'runtime/pythonw.exe'
    if not python.exists(): raise RuntimeError('请使用便携版运行在线安装')
    changed = []; child = None
    try:
        wait_process(pid)
        changed = replace_files(root, workspace/'stage', backup)
        token = uuid.uuid4().hex
        marker = workspace/(token+'.ready')
        child = subprocess.Popen([str(python), str(root/'gui.py'), '--update-healthcheck', str(marker)], cwd=root)
        deadline = time.monotonic()+health_timeout
        while time.monotonic() < deadline:
            if marker.exists():
                result.write_text(json.dumps({'ok': True, 'message': '更新成功，旧文件备份：'+str(backup)}, ensure_ascii=False), encoding='utf-8')
                return
            if child.poll() is not None: break
            time.sleep(.3)
        raise RuntimeError('新版启动检查未通过')
    except Exception as exc:
        if child and child.poll() is None:
            child.terminate(); child.wait(timeout=10)
        if changed: rollback(root, backup, changed)
        result.write_text(json.dumps({'ok': False, 'message': '更新失败，已尝试恢复旧文件：'+str(exc)}, ensure_ascii=False), encoding='utf-8')
        if changed: subprocess.Popen([str(python), str(root/'gui.py')], cwd=root)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--pid', type=int, required=True)
    args = parser.parse_args()
    run(args.root.resolve(), args.workspace.resolve(), args.pid)
