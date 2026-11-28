"""Request a legal End Phase through the verified duel engine command API.

The one-shot thread rechecks duel identity, own turn and Main Phase before
calling DLL_DuelComMovePhase(5). No game code is patched or timer hooked.
"""
import ctypes as c
from ctypes import wintypes as w
import struct

MOVE_PHASE_CODE = bytes.fromhex('e92bb02800')
MOVE_PHASE_CODES = {0x1473948: MOVE_PHASE_CODE, 0x1494948: MOVE_PHASE_CODE,
                    0x14b5948: bytes.fromhex('e9eb1f2900')}


def command_code(module, engine_rva, token, turn):
    engine, players, own = token
    if own not in (0, 1) or type(turn) is not int or not 0 <= turn <= 10000:
        raise ValueError('回合结束请求无效')
    code = bytearray(bytes.fromhex('4883ec28')); branches=[]
    def mov_rax(value):code.extend(b'\x48\xb8'+struct.pack('<Q',value))
    def reject():
        code.extend(b'\x0f\x85');branches.append(len(code));code.extend(b'\0'*4)
    def pointer(slot, value):
        mov_rax(slot);code.extend(b'\x48\xba'+struct.pack('<Q',value)+b'\x48\x39\x10');reject()
    def number(base,offset,value):
        mov_rax(base);code.extend(b'\x81\xb8'+struct.pack('<II',offset,value));reject()
    pointer(module+engine_rva,engine);pointer(module+engine_rva+0x18,players)
    number(engine,4,own);number(engine,0x4c4,0)
    number(players,0x47f8,own);number(players,0x4804,turn);number(players,0x480c,2)
    code.extend(b'\xb9\x05\x00\x00\x00');mov_rax(module+0x4920)
    code.extend(bytes.fromhex('ffd0b801000000eb02'))
    rejected=len(code);code.extend(bytes.fromhex('31c04883c428c3'))
    for branch in branches:struct.pack_into('<i',code,branch,rejected-branch-4)
    return bytes(code)


def request_end_turn(pid,module,engine_rva,token,turn):
    expected_code=MOVE_PHASE_CODES.get(engine_rva)
    if expected_code is None:raise RuntimeError('结束回合引擎版本未验证，未执行')
    code=command_code(module,engine_rva,token,turn)
    k=c.WinDLL('kernel32',use_last_error=True)
    specs=[('OpenProcess',[w.DWORD,w.BOOL,w.DWORD],w.HANDLE),
        ('CloseHandle',[w.HANDLE],w.BOOL),
        ('ReadProcessMemory',[w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)],w.BOOL),
        ('WriteProcessMemory',[w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)],w.BOOL),
        ('VirtualAllocEx',[w.HANDLE,c.c_void_p,c.c_size_t,w.DWORD,w.DWORD],c.c_void_p),
        ('VirtualFreeEx',[w.HANDLE,c.c_void_p,c.c_size_t,w.DWORD],w.BOOL),
        ('FlushInstructionCache',[w.HANDLE,c.c_void_p,c.c_size_t],w.BOOL),
        ('CreateRemoteThread',[w.HANDLE,c.c_void_p,c.c_size_t,c.c_void_p,c.c_void_p,w.DWORD,c.c_void_p],w.HANDLE),
        ('WaitForSingleObject',[w.HANDLE,w.DWORD],w.DWORD),
        ('GetExitCodeThread',[w.HANDLE,c.POINTER(w.DWORD)],w.BOOL)]
    for name,args,result in specs:f=getattr(k,name);f.argtypes=args;f.restype=result
    h=k.OpenProcess(0x43a,False,pid)
    if not h:raise c.WinError(c.get_last_error())
    allocation=thread=None;completed=True
    try:
        check=c.create_string_buffer(5);count=c.c_size_t()
        if not k.ReadProcessMemory(h,module+0x4920,check,5,c.byref(count)) or count.value!=5 or check.raw!=expected_code:
            raise RuntimeError('结束回合指令不匹配，未执行')
        allocation=k.VirtualAllocEx(h,None,4096,0x3000,0x40)
        if not allocation:raise c.WinError(c.get_last_error())
        if not k.WriteProcessMemory(h,allocation,code,len(code),c.byref(count)) or count.value!=len(code):
            raise RuntimeError('结束回合请求写入失败')
        if not k.FlushInstructionCache(h,allocation,len(code)):raise c.WinError(c.get_last_error())
        thread=k.CreateRemoteThread(h,None,0,allocation,None,0,None)
        if not thread:raise c.WinError(c.get_last_error())
        completed=False
        if k.WaitForSingleObject(thread,3000)!=0:
            raise RuntimeError('结束回合请求超时，已停用；临时请求内存保留至游戏退出')
        completed=True;exit_code=w.DWORD()
        if not k.GetExitCodeThread(thread,c.byref(exit_code)):raise c.WinError(c.get_last_error())
        if exit_code.value not in (0,1):raise RuntimeError('结束回合请求执行异常')
        return exit_code.value==1
    finally:
        if thread:k.CloseHandle(thread)
        if allocation and completed:k.VirtualFreeEx(h,allocation,0,0x8000)
        k.CloseHandle(h)
