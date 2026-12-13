"""Opt-in, build-pinned Unity animation time scale with a separate restore worker.

Only a four-byte TimeManager value is changed. No timer hooks or game file
patches. The parent sends a short lease; loss of the GUI restores the value.
"""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import queue
import struct
import subprocess
import sys
import threading
import time

UNITY_SHA256 = '78ec69dab5574f216863eec417c8dc3d7ac1916e6922b2b6658efe78fe185456'
GETTER_RVA = 0xb7c60
GETTER_CODE = bytes.fromhex('488b05c17de601f30f1080ac010000c3')
MANAGER_RVA = 0x1f1fa28
SCALE_OFFSET = 0x1ac
RATES = (1.0, 1.5, 2.0, 3.0)


def valid_rate(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value not in RATES:
        raise ValueError('动画倍率只能为1、1.5、2或3')
    return float(value)


def desired_rate(enabled, rate, runner, worker):
    """A running automatic task owns the scale, before any OCR recognition."""
    rate = valid_rate(rate)
    if not enabled or not runner or not worker or not worker.is_alive():
        return 1.0
    if getattr(runner,'has_orb',False) is True or runner.controls.paused or runner.controls.quit_requested or runner.stop_requested:
        return 1.0
    return rate


class UnityTime:
    def __init__(self, pid):
        from pve_memory import Module
        self.handle = None
        self.address = None
        self.original = self.applied = None
        self.k = k = c.WinDLL('kernel32', use_last_error=True)
        specs = [
            ('OpenProcess', [w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            ('CloseHandle', [w.HANDLE], w.BOOL),
            ('QueryFullProcessImageNameW', [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)], w.BOOL),
            ('CreateToolhelp32Snapshot', [w.DWORD, w.DWORD], w.HANDLE),
            ('Module32FirstW', [w.HANDLE, c.POINTER(Module)], w.BOOL),
            ('Module32NextW', [w.HANDLE, c.POINTER(Module)], w.BOOL),
            ('ReadProcessMemory', [w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(c.c_size_t)], w.BOOL),
            ('WriteProcessMemory', [w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(c.c_size_t)], w.BOOL),
        ]
        for name, args, result in specs:
            f = getattr(k, name); f.argtypes = args; f.restype = result
        self.handle = k.OpenProcess(0x1038, False, pid)
        if not self.handle:
            raise c.WinError(c.get_last_error())
        try:
            buf = c.create_unicode_buffer(32768); size = w.DWORD(len(buf))
            if not k.QueryFullProcessImageNameW(self.handle, 0, buf, c.byref(size)):
                raise c.WinError(c.get_last_error())
            if Path(buf.value).name.lower() != 'dlpc.exe':
                raise RuntimeError('动画加速目标不是决斗链接游戏')
            snapshot = k.CreateToolhelp32Snapshot(0x18, pid)
            if snapshot == c.c_void_p(-1).value:
                raise c.WinError(c.get_last_error())
            try:
                m = Module(); m.size = c.sizeof(m)
                ok = k.Module32FirstW(snapshot, c.byref(m)); found = None
                while ok:
                    if m.name.lower() == 'unityplayer.dll':
                        found = (int(m.base), m.path); break
                    ok = k.Module32NextW(snapshot, c.byref(m))
            finally:
                k.CloseHandle(snapshot)
            if not found:
                raise RuntimeError('Unity引擎尚未载入')
            self.base, path = found
            if hashlib.sha256(Path(path).read_bytes()).hexdigest() != UNITY_SHA256:
                raise RuntimeError('Unity版本不匹配，动画加速未写入')
            if self.read(self.base + GETTER_RVA, len(GETTER_CODE)) != GETTER_CODE:
                raise RuntimeError('Unity计时指令不匹配，动画加速未写入')
        except Exception:
            self.close(); raise

    def read(self, address, size):
        data = c.create_string_buffer(size); count = c.c_size_t()
        if not self.k.ReadProcessMemory(self.handle, address, data, size, c.byref(count)) or count.value != size:
            raise c.WinError(c.get_last_error())
        return data.raw

    def write(self, address, value):
        data = struct.pack('<f', value); count = c.c_size_t()
        if not self.k.WriteProcessMemory(self.handle, address, data, 4, c.byref(count)) or count.value != 4:
            raise c.WinError(c.get_last_error())
        if self.read(address, 4) != data:
            raise RuntimeError('动画倍率回读校验失败')

    def manager(self):
        p = struct.unpack('<Q', self.read(self.base + MANAGER_RVA, 8))[0]
        if not 0x10000 <= p < 0x7fffffffffff or p % 8:
            raise RuntimeError('Unity计时对象未就绪')
        return p

    def set_rate(self, rate):
        rate = valid_rate(rate)
        if rate == 1.0:
            self.restore(); return
        address = self.manager() + SCALE_OFFSET
        if self.address is not None and self.address != address:
            self.restore()
        current = struct.unpack('<f', self.read(address, 4))[0]
        if self.address is None:
            # Do not override loading, pause or cutscene-owned time scales.
            if current != 1.0:
                return
            self.address, self.original = address, current
        elif current != self.applied:
            self.address = self.original = self.applied = None
            # Scene changes may reset to normal speed. Respect a game-owned
            # pause/slowdown, then resume acceleration once it returns to 1.
            if current != 1.0:
                return
            self.address, self.original = address, current
        if current != rate:
            # Record ownership before a write, so failed readback still restores.
            self.applied = rate
            self.write(address, rate)

    def restore(self):
        if self.address is None:
            return
        address, original, applied = self.address, self.original, self.applied
        if self.manager() + SCALE_OFFSET == address:
            current = struct.unpack('<f', self.read(address, 4))[0]
            if current == applied:
                self.write(address, original)
        self.address = self.original = self.applied = None

    def close(self):
        if self.handle:
            try:
                self.restore()
            finally:
                self.k.CloseHandle(self.handle); self.handle = None


class AnimationSpeed:
    """Lazy child process; GUI heartbeats grant a maximum two-second lease."""
    def __init__(self):
        self.process = None
        self.pid = None
        self.failed = False
        self.last_request = 1.0

    def update(self, pid, rate):
        rate = valid_rate(rate)
        if self.process and self.process.poll() is not None:
            self.process = None; self.failed = True
            raise RuntimeError('动画加速已停用，详见 diagnostics/animation_speed.log；取消勾选后可重试')
        if self.pid is not None and self.pid != pid:
            self.close()
        if not self.process:
            if rate == 1 or self.failed:
                return
            logfile = Path(__file__).parent / 'diagnostics' / 'animation_speed.log'
            logfile.parent.mkdir(exist_ok=True)
            with logfile.open('ab') as log:
                self.process = subprocess.Popen(
                    [sys.executable, str(Path(__file__).resolve()), '--worker', str(pid)],
                    stdin=subprocess.PIPE, stdout=log, stderr=log,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            self.pid = pid
        message = (json.dumps({'rate': rate}) + '\n').encode('ascii')
        try:
            self.process.stdin.write(message); self.process.stdin.flush()
        except (OSError, ValueError):
            self.failed = True
            raise RuntimeError('动画加速守护进程已退出，任务仍可继续')
        if rate != self.last_request:
            logging.info('动画倍率：%s倍（自动任务期间持续生效）', rate)
            self.last_request = rate

    def close(self):
        process, self.process = self.process, None
        self.pid = None; self.last_request = 1.0
        if process:
            try:
                process.stdin.close()
                process.wait(timeout=3)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                # Never kill a restore worker; its lease expires independently.
                logging.warning('动画恢复进程尚未退出，请检查动画日志')


def worker(pid):
    k = c.WinDLL('kernel32', use_last_error=True)
    k.CreateMutexW.argtypes = [c.c_void_p, w.BOOL, w.LPCWSTR]; k.CreateMutexW.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    mutex = k.CreateMutexW(None, False, f'Local\\DLAssistantAnimationSpeed.{pid}')
    if not mutex or c.get_last_error() == 183:
        if mutex: k.CloseHandle(mutex)
        raise RuntimeError('已有动画加速进程控制此游戏')
    inbox = queue.Queue()
    def receive():
        try:
            # A blocked BufferedReader daemon prevents clean interpreter exit
            # when the lease expires while the GUI still holds its pipe open.
            pending = b''
            while True:
                chunk = os.read(0, 256)
                if not chunk:
                    break
                pending += chunk
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    inbox.put((time.monotonic(), json.loads(line)))
                if len(pending) > 1024:
                    raise ValueError('invalid animation heartbeat')
        finally:
            inbox.put((time.monotonic(), None))
    threading.Thread(target=receive, daemon=True).start()
    memory = None
    try:
        memory = UnityTime(pid)
        last = time.monotonic()
        while True:
            try:
                sent, message = inbox.get(timeout=.1)
                if message is None:
                    break
                if time.monotonic() - sent > 2:
                    break
                memory.set_rate(valid_rate(message['rate']))
                last = sent
            except queue.Empty:
                if time.monotonic() - last > 2:
                    break
    finally:
        try:
            if memory: memory.close()
        finally:
            k.CloseHandle(mutex)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    try:
        worker(int(sys.argv[2]))
    except Exception:
        logging.exception('动画加速退出，已尝试恢复原始倍率')
        sys.exit(1)
