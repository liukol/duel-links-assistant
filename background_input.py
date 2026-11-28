"""Opt-in, reversible input hooks for one verified x64 Unity player build.

Only UnityPlayer's import slots are changed, during an individual input action.
No disk patch, global input hook, DLL loader, or real cursor movement is used.
"""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import logging
import struct
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from pve_memory import Module, stable_engine

SUPPORTED_SHA256 = '78ec69dab5574f216863eec417c8dc3d7ac1916e6922b2b6658efe78fe185456'
IMPORTS = {
    'GetCursorPos': 0x19f5ae8, 'GetForegroundWindow': 0x19f5a30,
    'GetActiveWindow': 0x19f5c08, 'GetFocus': 0x19f5cd8,
    'GetKeyState': 0x19f5a48, 'GetAsyncKeyState': 0x19f5d20,
    'SetCursorPos': 0x19f5c90, 'SetForegroundWindow': 0x19f5b50,
    'SetFocus': 0x19f5cd0, 'ClipCursor': 0x19f5ca0,
    'SetCapture': 0x19f5a00, 'ReleaseCapture': 0x19f5a08,
    'GetRawInputData': 0x19f59c0,
}
RAW_HANDLE = 0x43485431
STRIDE = 256
_LOCK = threading.Lock()
_CACHE = {}


def callback(name, state, index, original=0):
    # Win64 leaf functions: caller-saved registers only, no external calls.
    code = b'\x49\xba' + struct.pack('<Q', state)
    code += b'\xf0\x49\xff\x82' + struct.pack('<I', 0x40+index*8)
    if name == 'GetRawInputData':
        # Only our private WM_INPUT marker is synthesized. Real device events
        # and all unrelated commands continue through the untouched API.
        body=bytearray();labels={};jumps=[]
        def emit(value):body.extend(bytes.fromhex(value))
        def branch(op,label):
            emit(op);jumps.append((len(body),label));body.extend(bytes(4))
        emit('81f9');body.extend(struct.pack('<I',RAW_HANDLE));branch('0f85','original')
        emit('81fa03000010');branch('0f85','original')
        emit('48b8');body.extend(struct.pack('<Q',state+0x600))
        emit('4d85c0');branch('0f85','copy')
        emit('41c7013000000031c0c3')
        labels['copy']=len(body)
        emit('41833930');branch('0f82','small')
        for offset in range(0,48,8):
            emit('488b50');body.append(offset);emit('498950');body.append(offset)
        emit('41c70130000000b830000000c3')
        labels['small']=len(body);emit('41c70130000000b8ffffffffc3')
        labels['original']=len(body);emit('48b8');body.extend(struct.pack('<Q',original));emit('ffe0')
        for offset,label in jumps:body[offset:offset+4]=struct.pack('<i',labels[label]-offset-4)
        code+=body
    elif name == 'GetCursorPos':
        code += bytes.fromhex('4885c9740c498b02488901b801000000c331c0c3')
    elif name in ('GetForegroundWindow', 'GetActiveWindow', 'GetFocus'):
        code += bytes.fromhex('498b4210c3')
    elif name in ('GetKeyState', 'GetAsyncKeyState'):
        code += bytes.fromhex('81f9ff0000007709418b848a00010000c331c0c3')
    elif name in ('SetFocus', 'SetCapture'):
        code += bytes.fromhex('4889c8c3')
    else:
        code += bytes.fromhex('b801000000c3')
    return code


class BackgroundInput:
    def __init__(self, game):
        self.game = game
        self.u = c.WinDLL('user32', use_last_error=True)
        self.k = c.WinDLL('kernel32', use_last_error=True)
        signatures = {
            'OpenProcess': ([w.DWORD,w.BOOL,w.DWORD], w.HANDLE),
            'CloseHandle': ([w.HANDLE], w.BOOL),
            'ReadProcessMemory': ([w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)], w.BOOL),
            'WriteProcessMemory': ([w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)], w.BOOL),
            'VirtualAllocEx': ([w.HANDLE,c.c_void_p,c.c_size_t,w.DWORD,w.DWORD], c.c_void_p),
            'VirtualProtectEx': ([w.HANDLE,c.c_void_p,c.c_size_t,w.DWORD,c.POINTER(w.DWORD)], w.BOOL),
            'FlushInstructionCache': ([w.HANDLE,c.c_void_p,c.c_size_t], w.BOOL),
            'CreateToolhelp32Snapshot': ([w.DWORD,w.DWORD], w.HANDLE),
            'Module32FirstW': ([w.HANDLE,c.POINTER(Module)], w.BOOL),
            'Module32NextW': ([w.HANDLE,c.POINTER(Module)], w.BOOL),
            'GetProcessTimes': ([w.HANDLE,*([c.POINTER(w.FILETIME)]*4)], w.BOOL),
        }
        for name, (args,result) in signatures.items():
            api = getattr(self.k,name); api.argtypes=args; api.restype=result
        self.handle = None

    def read(self, address, size):
        data=c.create_string_buffer(size); count=c.c_size_t()
        if not self.k.ReadProcessMemory(self.handle,address,data,size,c.byref(count)) or count.value!=size:
            raise RuntimeError('后台输入读取失败，已停止操作')
        return data.raw

    def write(self, address, data):
        count=c.c_size_t()
        if not self.k.WriteProcessMemory(self.handle,address,data,len(data),c.byref(count)) or count.value!=len(data):
            raise RuntimeError('后台输入写入失败，已停止操作')

    def patch(self, address, data):
        old=w.DWORD()
        if not self.k.VirtualProtectEx(self.handle,address,len(data),4,c.byref(old)):
            raise RuntimeError('后台输入无法保护接口区域')
        try:
            self.write(address,data)
            if self.read(address,len(data))!=data:
                raise RuntimeError('后台输入接口回读不一致')
        finally:
            ignored=w.DWORD()
            if not self.k.VirtualProtectEx(self.handle,address,len(data),old.value,c.byref(ignored)):
                raise RuntimeError('后台输入接口保护恢复失败')

    def attach(self):
        if c.sizeof(c.c_void_p)!=8:
            raise RuntimeError('后台输入需要64位脚本运行时')
        if not self.u.IsWindow(self.game.hwnd) or self.u.IsIconic(self.game.hwnd):
            raise RuntimeError('后台模式需要游戏窗口保持展开；可以遮挡，不能最小化')
        pid=w.DWORD(); self.u.GetWindowThreadProcessId(self.game.hwnd,c.byref(pid))
        self.handle=self.k.OpenProcess(0xc38,False,pid.value)
        if not self.handle: raise RuntimeError('无法打开游戏进程，后台模式不会回退到抢鼠标')
        times=[w.FILETIME() for _ in range(4)]
        if not self.k.GetProcessTimes(self.handle,*[c.byref(t) for t in times]):
            raise RuntimeError('无法确认游戏进程身份')
        identity=(pid.value,times[0].dwHighDateTime,times[0].dwLowDateTime)
        snapshot=self.k.CreateToolhelp32Snapshot(0x18,pid.value)
        if snapshot==c.c_void_p(-1).value:raise RuntimeError('无法读取游戏模块')
        module=Module();module.size=c.sizeof(module);found=None
        try:
            ok=self.k.Module32FirstW(snapshot,c.byref(module))
            while ok:
                if module.name.casefold()=='unityplayer.dll':
                    found=(module.base,Path(module.path));break
                ok=self.k.Module32NextW(snapshot,c.byref(module))
        finally:self.k.CloseHandle(snapshot)
        if not found:raise RuntimeError('未找到Unity引擎')
        base,path=found
        entry=_CACHE.get(identity)
        if entry is None:
            if hashlib.sha256(path.read_bytes()).hexdigest()!=SUPPORTED_SHA256:
                raise RuntimeError('Unity引擎版本未验证，已阻止后台Hook')
            block=self.k.VirtualAllocEx(self.handle,None,8192,0x3000,4)
            if not block:raise RuntimeError('无法分配后台输入状态')
            state=block+4096
            originals={name:self.read(base+rva,8) for name,rva in IMPORTS.items()}
            for i,name in enumerate(IMPORTS):
                self.write(block+i*STRIDE,callback(name,state,i,int.from_bytes(originals[name],'little')))
            old=w.DWORD()
            if not self.k.VirtualProtectEx(self.handle,block,4096,0x20,c.byref(old)):
                raise RuntimeError('无法建立后台输入回调')
            if not self.k.FlushInstructionCache(self.handle,block,4096):
                raise RuntimeError('后台输入回调缓存同步失败')
            entry={'base':base,'block':block,'state':state,
                   'original':originals}
            _CACHE[identity]=entry
            logging.info('后台输入：Unity版本核对通过，不使用全局鼠标；窗口不能最小化')
        if entry['base']!=base:raise RuntimeError('游戏模块已切换，请重启游戏后重试')
        self.entry=entry
        for name,rva in IMPORTS.items():
            if self.read(base+rva,8)!=entry['original'][name]:
                raise RuntimeError('游戏输入接口已被其他模块修改，已阻止覆盖')
        self.write(entry['state']+0x100,bytes(1024))
        self.write(entry['state']+16,struct.pack('<Q',self.game.hwnd))

    @contextmanager
    def operation(self):
        with _LOCK:
            installed=[]
            try:
                self.attach()
                with stable_engine(self.handle):
                    try:
                        for i,(name,rva) in enumerate(IMPORTS.items()):
                            installed.append((self.entry['base']+rva,self.entry['original'][name]))
                            self.patch(self.entry['base']+rva,struct.pack('<Q',self.entry['block']+i*STRIDE))
                    except BaseException:
                        self.restore(installed)
                        installed.clear()
                        raise
                for msg,wp in ((0x1c,1),(6,1),(7,0)):self.send(msg,wp)
                time.sleep(.05)
                yield self
            finally:
                try:
                    if installed:
                        with stable_engine(self.handle):
                            self.restore(installed)
                finally:
                    if self.handle:self.k.CloseHandle(self.handle);self.handle=None
                # Allocation is reused by process creation identity, and is kept
                # until game exit so in-flight callbacks never access freed code.

    def restore(self, installed):
        errors=[]
        for address,original in reversed(installed):
            try:self.patch(address,original)
            except Exception as error:errors.append(error)
        if errors:
            raise RuntimeError('后台输入接口恢复失败，请停止脚本并重新启动游戏') from errors[0]

    def post(self, message, wparam=0, lparam=0):
        if not self.u.PostMessageW(self.game.hwnd,message,wparam,lparam):
            raise RuntimeError('后台消息发送失败，不回退到前台输入')

    def send(self, message, wparam=0, lparam=0):
        api=self.u.SendMessageTimeoutW
        api.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM,w.UINT,w.UINT,c.POINTER(c.c_size_t)]
        api.restype=c.c_size_t
        result=c.c_size_t()
        if not api(self.game.hwnd,message,wparam,lparam,3,1500,c.byref(result)):
            raise RuntimeError('游戏未及时接收后台输入，已停止操作')

    def settle_mouse(self):
        # Keep the private coordinates installed until Unity samples subsequent
        # frames, rather than restoring while a posted click is still queued.
        initial=int.from_bytes(self.read(self.entry['state']+0x40,8),'little')
        started=time.monotonic()
        while time.monotonic()-started<1.5:
            time.sleep(.01)
            samples=int.from_bytes(self.read(self.entry['state']+0x40,8),'little')-initial
            if samples>=2 and time.monotonic()-started>=.06:return
        raise RuntimeError('游戏未更新后台鼠标状态，已停止操作')

    def point(self, relative):
        x,y=self.game.point(relative)
        self.write(self.entry['state'],struct.pack('<ii',x,y))
        point=w.POINT(x,y)
        if not self.u.ScreenToClient(self.game.hwnd,c.byref(point)):
            raise RuntimeError('后台坐标转换失败')
        return (point.x&65535)|((point.y&65535)<<16)

    def key(self, key, pressed):
        self.write(self.entry['state']+0x100+key*4,struct.pack('<I',0x8000 if pressed else 0))

    def click(self, relative):
        with self.operation():
            point=self.point(relative);self.send(0x200,0,point)
            self.key(1,True)
            try:self.send(0x201,1,point);self.settle_mouse()
            finally:self.key(1,False);self.send(0x202,0,point)
            self.settle_mouse()

    def drag(self, start, end):
        with self.operation():
            point=self.point(start);self.send(0x200,0,point)
            self.key(1,True);self.send(0x201,1,point)
            try:
                for step in range(1,13):
                    point=self.point(tuple(float(a)+(float(b)-float(a))*step/12 for a,b in zip(start,end)))
                    self.post(0x200,1,point);time.sleep(.025)
            finally:self.key(1,False);self.send(0x202,0,point)
            self.settle_mouse()

    def scroll(self, relative, ticks):
        if not ticks:return
        with self.operation():
            point=self.point(relative);self.post(0x200,0,point)
            header=struct.pack('<IIQQ',0,48,0,1)
            mouse=struct.pack('<HHHHIiiI',0,0,0x400,(120 if ticks>0 else -120)&65535,0,0,0,0)
            self.write(self.entry['state']+0x600,header+mouse)
            for _ in range(abs(ticks)):
                self.post(0xff,1,RAW_HANDLE);time.sleep(.08)

    def escape(self):
        with self.operation():
            self.point((.5,.5));self.key(27,True);self.post(0x100,27,1)
            try:time.sleep(.12)
            finally:self.key(27,False);self.post(0x101,27,0xc0000001)
            time.sleep(.05)
